"""
Unified Signal Schema

Defines the standardized event structure that normalizes webhooks
from Jira and GitLab into a consistent format suitable for
OpenTelemetry export.

"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Dict, Any


class EventType(str, Enum):
    """
    Enumeration of workflow event types.
    
    These represent the key stages in a software delivery workflow
    that we track for DORA metrics calculation.
    """
    # Jira Events
    ISSUE_CREATED = "issue.created"
    ISSUE_UPDATED = "issue.updated"
    ISSUE_TRANSITIONED = "issue.transitioned"
    
    # Git Events
    BRANCH_CREATED = "branch.created"
    COMMIT_PUSHED = "commit.pushed"
    
    # Merge Request Events
    MR_OPENED = "mr.opened"
    MR_MERGED = "mr.merged"
    
    # CI/CD Events
    PIPELINE_STARTED = "pipeline.started"
    PIPELINE_COMPLETED = "pipeline.completed"
    
    # Deployment Events
    DEPLOYMENT_STARTED = "deployment.started"
    DEPLOYMENT_COMPLETED = "deployment.completed"


class EventSource(str, Enum):
    """Source system for the event."""
    JIRA = "jira"
    GITLAB = "gitlab"


def _utc_now() -> datetime:
    """Return current UTC time as timezone-aware datetime."""
    return datetime.now(timezone.utc)


@dataclass
class UnifiedEvent:
    """
    Unified Signal Schema for workflow events.
    
    This schema normalizes events from Jira and GitLab into a 
    consistent structure. Each UnifiedEvent maps to an OpenTelemetry
    span when exported.
    
    Attributes:
        trace_id: Deterministic ID linking related events (MD5 of Jira key)
        span_id: Unique identifier for this specific event
        event_type: The type of workflow event
        source: Origin system (Jira or GitLab)
        timestamp: When the event occurred
        jira_key: The Jira issue key for correlation
        ...
    """
    # === Correlation Fields (OpenTelemetry compatible) ===
    trace_id: str
    span_id: str
    event_type: EventType
    source: EventSource
    timestamp: datetime
    
    # === Optional Correlation ===
    jira_key: Optional[str] = None
    parent_span_id: Optional[str] = None
    
    # === Metadata ===
    received_at: datetime = field(default_factory=_utc_now)
    project: str = ""
    user: str = ""
    
    # === Event-Specific Fields ===
    environment: Optional[str] = None
    status: Optional[str] = None
    previous_status: Optional[str] = None
    ref: Optional[str] = None
    commit_sha: Optional[str] = None
    pipeline_id: Optional[str] = None
    
    # === Debugging ===
    raw_payload: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "event_type": self.event_type.value,
            "source": self.source.value,
            "jira_key": self.jira_key,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "received_at": self.received_at.isoformat() if self.received_at else None,
            "project": self.project,
            "user": self.user,
            "environment": self.environment,
            "status": self.status,
            "previous_status": self.previous_status,
            "ref": self.ref,
            "commit_sha": self.commit_sha,
            "pipeline_id": self.pipeline_id,
        }
    
    def to_otel_attributes(self) -> Dict[str, str]:
        """
        Convert to OpenTelemetry span attributes.
        
        Returns dict suitable for span.set_attributes()
        """
        attrs = {
            "workflow.jira_key": self.jira_key or "",
            "workflow.event_type": self.event_type.value,
            "workflow.source": self.source.value,
            "workflow.project": self.project,
            "workflow.user": self.user,
        }
        if self.status:
            attrs["workflow.status"] = self.status
        if self.environment:
            attrs["workflow.environment"] = self.environment
        if self.ref:
            attrs["git.ref"] = self.ref
        if self.commit_sha:
            attrs["git.commit.sha"] = self.commit_sha
        if self.pipeline_id:
            attrs["cicd.pipeline.id"] = self.pipeline_id
        return attrs
