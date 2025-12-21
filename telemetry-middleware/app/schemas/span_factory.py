"""
Span Factory - Creates OpenTelemetry spans from UnifiedEvents

This module bridges the gap between our UnifiedEvent schema and
OpenTelemetry's span API, ensuring consistent trace context.

TE-38: Fixed to use function-based mappers from mappers.py

Author: Yvette Nartey
Thesis: Unified Workflow Observability in Platform Engineering
"""

import logging
from typing import Tuple, Optional, Any, Dict
from datetime import datetime, timezone

# OpenTelemetry imports
from opentelemetry import trace
from opentelemetry import trace
from opentelemetry.trace import (
    Span, Status, StatusCode, SpanKind,
    SpanContext, TraceFlags, TraceState 
)

# Local imports
from app.schemas.unified_schema import UnifiedEvent, EventType, EventSource
from app.schemas.correlation_engine import CorrelationEngine
from app.schemas.mappers import (
    map_jira_event,
    map_gitlab_push_event,
    map_gitlab_mr_event,
    map_gitlab_pipeline_event,
    map_gitlab_deployment_event,
)

logger = logging.getLogger(__name__)

def add_span_event(span: Span, name: str, attributes: Dict[str, Any] = None):
    """
    Adds a structured event (log) to a span.
    """
    if not attributes:
        attributes = {}
    
    # Ensure all attribute values are of a type OpenTelemetry can handle
    safe_attributes = {k: str(v) if v is not None else "" for k, v in attributes.items()}
    
    span.add_event(name=name, attributes=safe_attributes)
    # This log is for console debugging, the span.add_event is for Jaeger
    logger.info(f"EVENT: {name} | SpanID: {span.get_span_context().span_id:x} | {safe_attributes}")


# Global tracer instance
_tracer: Optional[trace.Tracer] = None
def get_tracer() -> trace.Tracer:
    """Get or create the global tracer instance."""
    global _tracer
    if _tracer is None:
        _tracer = trace.get_tracer(
            "telemetry-middleware",
            "1.0.0",
            schema_url="https://opentelemetry.io/schemas/1.21.0"
        )
    return _tracer


class SpanFactory:
    """
    Factory for creating OpenTelemetry spans from UnifiedEvents.
    
    Handles:
    - Deterministic trace context injection
    - Span attribute mapping
    - Parent-child relationships
    - Span lifecycle management
    """
    
    def __init__(self):
        self.tracer = get_tracer()
        self.correlation_engine = CorrelationEngine()
    
    def create_span_from_event(self, event: UnifiedEvent) -> Span:
        """
        Create an OpenTelemetry span from a UnifiedEvent.
        
        The span is created with deterministic trace context based on
        the Jira key, allowing all related events to appear in the
        same trace in Jaeger.
        
        Args:
            event: The UnifiedEvent to create a span for
            
        Returns:
            An active OpenTelemetry span
        """
        # Create span name from event type
        span_name = f"{event.source.value}.{event.event_type.value}"
        
        # This ensures the correct types are used and consolidates OTEL logic.
        span_context = SpanContext(
            trace_id=int(event.trace_id, 16),
            span_id=int(event.span_id, 16),
            is_remote=True,  # This tells OTEL we are linking to a remote context
            trace_flags=TraceFlags.SAMPLED, # Use the TraceFlags enum member
            trace_state=TraceState()
        )
        
        # Create a parent context containing our remote span context
        parent_context = trace.set_span_in_context(
            trace.NonRecordingSpan(span_context)
        )
        
        # Start the new span as a child of the remote context
        span = self.tracer.start_span(
            name=span_name,
            context=parent_context, # Use the correctly constructed parent context
            kind=SpanKind.SERVER,
        )
                
        # Add standard attributes
        self._add_standard_attributes(span, event)
        
        # Add event-specific attributes
        self._add_event_attributes(span, event)
        
        return span
    
    def _add_standard_attributes(self, span: Span, event: UnifiedEvent) -> None:
        """Add standard attributes present on all spans."""
        # Core workflow attributes
        span.set_attribute("workflow.trace_id", event.trace_id)
        span.set_attribute("workflow.span_id", event.span_id)
        span.set_attribute("workflow.event_type", event.event_type.value)
        span.set_attribute("workflow.source", event.source.value)
        
        # Jira correlation
        if event.jira_key:
            span.set_attribute("workflow.jira_key", event.jira_key)
        
        # Project and user
        if event.project:
            span.set_attribute("workflow.project", event.project)
        if event.user:
            span.set_attribute("workflow.user", event.user)
        
        # Timestamps
        if event.timestamp:
            span.set_attribute("workflow.timestamp", event.timestamp.isoformat())
        if event.received_at:
            span.set_attribute("workflow.received_at", event.received_at.isoformat())
    
    def _add_event_attributes(self, span: Span, event: UnifiedEvent) -> None:
        """
        Add event-type-specific attributes.
        
        Uses ONLY fields that exist in UnifiedEvent:
        - ref (git reference like refs/heads/branch-name)
        - commit_sha
        - pipeline_id
        - environment
        - status
        - previous_status
        """
        
        # === Git Reference ===
        if event.ref:
            span.set_attribute("git.ref", event.ref)
            # Extract branch name from refs/heads/branch-name format
            if event.ref.startswith("refs/heads/"):
                branch_name = event.ref.replace("refs/heads/", "")
                span.set_attribute("git.branch", branch_name)
            elif event.ref.startswith("refs/tags/"):
                tag_name = event.ref.replace("refs/tags/", "")
                span.set_attribute("git.tag", tag_name)
        
        # === Commit SHA ===
        if event.commit_sha:
            span.set_attribute("git.commit.sha", event.commit_sha)
            span.set_attribute("git.commit.short", event.commit_sha[:8])
        
        # === Pipeline ===
        if event.pipeline_id:
            span.set_attribute("ci.pipeline.id", str(event.pipeline_id))
        
        # === Deployment ===
        if event.environment:
            span.set_attribute("deployment.environment", event.environment)
        
        # === Status ===
        if event.status:
            span.set_attribute("workflow.status", event.status)
        
        if event.previous_status:
            span.set_attribute("workflow.previous_status", event.previous_status)
    
    def end_span_success(self, span: Span) -> None:
        """End a span with success status."""
        span.set_status(Status(StatusCode.OK))
        span.end()
        logger.debug("Span ended successfully")
    
    def end_span_error(self, span: Span, error: Exception) -> None:
        """End a span with error status."""
        span.set_status(Status(StatusCode.ERROR, str(error)))
        span.record_exception(error)
        span.end()
        logger.debug(f"Span ended with error: {error}")
    
    def _map_gitlab_payload(self, payload: dict) -> Optional[UnifiedEvent]:
        """
        Map GitLab payload to UnifiedEvent using the appropriate mapper function.
        
        Determines event type from object_kind and calls the right mapper.
        """
        object_kind = payload.get("object_kind", "")
        
        if object_kind == "push":
            return map_gitlab_push_event(payload)
        elif object_kind == "merge_request":
            return map_gitlab_mr_event(payload)
        elif object_kind == "pipeline":
            return map_gitlab_pipeline_event(payload)
        elif object_kind == "deployment":
            return map_gitlab_deployment_event(payload)
        else:
            # Try push event as fallback (for tag pushes, etc.)
            logger.warning(f"Unknown GitLab object_kind: {object_kind}, trying push mapper")
            return map_gitlab_push_event(payload)
    
    def create_span_from_webhook(
        self, 
        source: str, 
        payload: dict
    ) -> Tuple[Span, UnifiedEvent]:
        """
        Create a span directly from a webhook payload.
        
        This is a convenience method that:
        1. Maps the payload to a UnifiedEvent using the appropriate mapper
        2. Creates a span from the event
        
        Args:
            source: "jira" or "gitlab"
            payload: The raw webhook payload
            
        Returns:
            Tuple of (span, event)
            
        Raises:
            ValueError: If source is not recognized or mapping fails
        """
        event: Optional[UnifiedEvent] = None
        
        # Map payload to UnifiedEvent using the appropriate mapper function
        if source == "jira":
            event = map_jira_event(payload)
        elif source == "gitlab":
            event = self._map_gitlab_payload(payload)
        else:
            raise ValueError(f"Unknown source: {source}. Expected 'jira' or 'gitlab'.")
        
        # Check if mapping succeeded
        if event is None:
            raise ValueError(
                f"Failed to map {source} payload to UnifiedEvent. "
                "Could not extract Jira key or event type."
            )
        
        # Create span from event
        span = self.create_span_from_event(event)
        
        # -- Use the new helper for structured logging ---
        add_span_event(span, "event.mapped", {"event.type": event.event_type.value})
        
        # Add correlation event
        if event.jira_key:
            add_span_event(
                span, 
                "correlation.success", 
                {"jira.key": event.jira_key, "trace.id": event.trace_id}
            )
        else:
            add_span_event(
                span, 
                "correlation.failed",
                {"reason": "Jira key not found in payload", "trace.id": event.trace_id}
            )
        
        return span, event


# =============================================================================
# Singleton Pattern
# =============================================================================

_span_factory: Optional[SpanFactory] = None


def get_span_factory() -> SpanFactory:
    """
    Get or create the global SpanFactory instance.
    
    Uses singleton pattern to ensure consistent tracer usage
    across all webhook handlers.
    """
    global _span_factory
    if _span_factory is None:
        _span_factory = SpanFactory()
        logger.info("SpanFactory initialized")
    return _span_factory


def reset_span_factory() -> None:
    """Reset the singleton (useful for testing)."""
    global _span_factory
    _span_factory = None
