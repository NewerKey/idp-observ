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
    Represents key stages in the software delivery workflow (DORA metrics).
    """
    # Jira Events
    ISSUE_CREATED = "issue.created"
    ISSUE_UPDATED = "issue.updated"
    ISSUE_TRANSITIONED = "issue.transitioned"
    
    # Git Events
    BRANCH_CREATED = "branch.created"
    COMMIT_PUSHED = "commit.pushed"
    
    # CI/CD & Deployment Events
    PIPELINE_STARTED = "pipeline.started"
    PIPELINE_COMPLETED = "pipeline.completed"
    DEPLOYMENT_STARTED = "deployment.started"
    DEPLOYMENT_COMPLETED = "deployment.completed"


class EventSource(str, Enum):
    """Source system for the event."""
    JIRA = "jira"
    GITLAB = "gitlab"


@dataclass
class UnifiedEvent:
    """
    Unified Signal Schema for workflow events.
    
    Normalizes events from Jira and GitLab into a consistent structure. 
    Each UnifiedEvent maps to an OpenTelemetry span when exported.
    """
    # === Core Correlation Fields ===
    trace_id: str
    span_id: str
    event_type: EventType
    source: EventSource
    timestamp: datetime
    
    # === Optional Correlation ===
    jira_key: Optional[str] = None
    parent_span_id: Optional[str] = None
    
    # === Metadata ===
    # Use lambda for simple timezone-aware factory
    received_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    project: str = ""
    user: str = ""
    
    # === Event-Specific Fields ===
    environment: Optional[str] = None
    status: Optional[str] = None
    previous_status: Optional[str] = None
    ref: Optional[str] = None
    commit_sha: Optional[str] = None
    pipeline_id: Optional[str] = None
    
    # === Debugging (Excluded from standard serialization) ===
    raw_payload: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert to dictionary for JSON serialization.
        Explicitly handles datetime formatting and excludes raw_payload.
        """
        def _fmt(dt: Optional[datetime]) -> Optional[str]:
            return dt.isoformat() if dt else None

        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "event_type": self.event_type.value,
            "source": self.source.value,
            "jira_key": self.jira_key,
            "timestamp": _fmt(self.timestamp),
            "received_at": _fmt(self.received_at),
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
        """
        # Base attributes that always exist
        attrs = {
            "workflow.jira_key": self.jira_key or "",
            "workflow.event_type": self.event_type.value,
            "workflow.source": self.source.value,
            "workflow.project": self.project,
            "workflow.user": self.user,
        }

        # Optional attribute mapping
        # (Internal Field -> OpenTelemetry Attribute Name)
        optional_mappings = {
            "status": "workflow.status",
            "environment": "workflow.environment",
            "ref": "git.ref",
            "commit_sha": "git.commit.sha",
            "pipeline_id": "cicd.pipeline.id",
        }

        for field_name, otel_key in optional_mappings.items():
            value = getattr(self, field_name)
            if value:
                attrs[otel_key] = str(value)

        return attrs