"""
Span Factory - Creates OpenTelemetry Spans with Deterministic Trace Context

This module bridges the correlation engine with OpenTelemetry. It creates
spans that use the deterministic TraceID derived from Jira keys, enabling
all events related to the same Jira issue to appear in a single trace.

"""

import logging
from datetime import datetime
from typing import Optional

from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode, Span, SpanContext, TraceFlags
from opentelemetry.context import Context
from opentelemetry.trace.propagation import set_span_in_context

from app.schemas.unified_schema import UnifiedEvent, EventType, EventSource
from app.schemas.correlation_engine import CorrelationEngine

logger = logging.getLogger(__name__)


class SpanFactory:
    """
    Factory for creating OpenTelemetry spans with deterministic trace context.
    
    The key insight: Instead of letting OpenTelemetry generate random TraceIDs,
    we inject our deterministic TraceID (from MD5 of Jira key) into the span context.
    This makes all events for the same Jira issue appear in one trace.
    """
    
    def __init__(self, service_name: str = "telemetry-middleware"):
        """
        Initialize the span factory.
        
        Args:
            service_name: Name of this service (for tracer)
        """
        self.service_name = service_name
        self.tracer = trace.get_tracer(service_name)
        self.correlation_engine = CorrelationEngine()
        
    def _create_deterministic_context(self, trace_id: str, span_id: str) -> SpanContext:
        """
        Create a SpanContext with our deterministic IDs.
        
        OpenTelemetry uses 128-bit trace IDs and 64-bit span IDs.
        Our MD5 hash gives us a 128-bit (32 hex char) trace ID.
        
        Args:
            trace_id: 32-character hex string from correlation engine
            span_id: 16-character hex string from correlation engine
            
        Returns:
            SpanContext with deterministic IDs
        """
        # Convert hex strings to integers
        trace_id_int = int(trace_id, 16)
        span_id_int = int(span_id, 16)
        
        return SpanContext(
            trace_id=trace_id_int,
            span_id=span_id_int,
            is_remote=False,
            trace_flags=TraceFlags(TraceFlags.SAMPLED),  # Ensure span is sampled
        )
    
    def create_span_from_event(self, event: UnifiedEvent) -> Span:
        """
        Create an OpenTelemetry span from a UnifiedEvent.
        
        This is the main method. It:
        1. Uses the event's trace_id and span_id (from correlation engine)
        2. Creates a span with appropriate attributes
        3. Sets timestamps from the original event
        
        Args:
            event: UnifiedEvent with correlation IDs
            
        Returns:
            An OpenTelemetry Span (already started)
        """
        # Create span name from event type
        # Format: "source.event_type" e.g., "jira.issue.created"
        span_name = f"{event.source.value}.{event.event_type.value}"
        
        # Create deterministic span context
        context = self._create_deterministic_context(event.trace_id, event.span_id)
        
        # Start span with our context
        # Note: We use start_span (not start_as_current_span) for more control
        span = self.tracer.start_span(
            name=span_name,
            kind=SpanKind.SERVER,  # These are incoming webhook events
            context=set_span_in_context(trace.NonRecordingSpan(context)),
        )
        
        # Add standard attributes
        self._add_event_attributes(span, event)
        
        # Add event for logging
        span.add_event(
            name=f"Received {event.event_type.value} webhook",
            attributes={
                "jira.key": event.jira_key or "unknown",
                "source": event.source.value,
            }
        )
        
        logger.info(
            f"📍 Created span: {span_name} | "
            f"TraceID: {event.trace_id[:8]}... | "
            f"JiraKey: {event.jira_key}"
        )
        
        return span
    
    def _add_event_attributes(self, span: Span, event: UnifiedEvent) -> None:
        """
        Add attributes to span based on UnifiedEvent fields.
        
        Uses OpenTelemetry semantic conventions where applicable.
        """
        # Core identification
        span.set_attribute("jira.key", event.jira_key or "unknown")
        span.set_attribute("event.type", event.event_type.value)
        span.set_attribute("event.source", event.source.value)
        span.set_attribute("event.timestamp", event.timestamp.isoformat())
        
        # Project context
        if event.project:
            span.set_attribute("project.key", event.project)
        
        # User context
        if event.user:
            span.set_attribute("user.name", event.user)
            
        # Status tracking (for transitions)
        if event.status:
            span.set_attribute("workflow.status", event.status)
        if event.previous_status:
            span.set_attribute("workflow.previous_status", event.previous_status)
            
        # Git context
        if event.branch:
            span.set_attribute("git.branch", event.branch)
        if event.commit_sha:
            span.set_attribute("git.commit.sha", event.commit_sha)
        if event.commit_message:
            span.set_attribute("git.commit.message", event.commit_message[:100])  # Truncate
            
        # MR context
        if event.mr_id:
            span.set_attribute("gitlab.mr.id", event.mr_id)
        if event.mr_title:
            span.set_attribute("gitlab.mr.title", event.mr_title)
            
        # Pipeline context
        if event.pipeline_id:
            span.set_attribute("gitlab.pipeline.id", event.pipeline_id)
        if event.pipeline_status:
            span.set_attribute("gitlab.pipeline.status", event.pipeline_status)
            
        # Deployment context
        if event.environment:
            span.set_attribute("deployment.environment", event.environment)
        if event.deployment_status:
            span.set_attribute("deployment.status", event.deployment_status)
            
        # Raw data reference
        if event.raw_payload:
            span.set_attribute("webhook.payload_size", len(str(event.raw_payload)))
    
    def create_span_from_webhook(
        self,
        source: str,
        payload: dict,
        event_type: Optional[str] = None
    ) -> tuple[Span, UnifiedEvent]:
        """
        Convenience method: Create span directly from webhook payload.
        
        This combines correlation + mapping + span creation in one call.
        
        Args:
            source: "jira" or "gitlab"
            payload: Raw webhook payload
            event_type: Optional event type hint
            
        Returns:
            Tuple of (Span, UnifiedEvent)
        """
        from app.schemas.mappers import (
            map_jira_event,
            map_gitlab_push_event,
            map_gitlab_mr_event,
            map_gitlab_pipeline_event,
            map_gitlab_deployment_event,
        )
        
        # Map payload to UnifiedEvent based on source
        if source == "jira":
            event = map_jira_event(payload)
        elif source == "gitlab":
            object_kind = payload.get("object_kind", "")
            if object_kind == "push":
                event = map_gitlab_push_event(payload)
            elif object_kind == "merge_request":
                event = map_gitlab_mr_event(payload)
            elif object_kind == "pipeline":
                event = map_gitlab_pipeline_event(payload)
            elif object_kind == "deployment":
                event = map_gitlab_deployment_event(payload)
            else:
                # Default to push event mapping
                event = map_gitlab_push_event(payload)
        else:
            raise ValueError(f"Unknown source: {source}")
        
        # Create span from event
        span = self.create_span_from_event(event)
        
        return span, event
    
    def end_span_success(self, span: Span) -> None:
        """Mark span as successful and end it."""
        span.set_status(Status(StatusCode.OK))
        span.end()
        
    def end_span_error(self, span: Span, error: Exception) -> None:
        """Mark span as failed, record exception, and end it."""
        span.set_status(Status(StatusCode.ERROR, str(error)))
        span.record_exception(error)
        span.end()


# Singleton instance for easy access
_span_factory: Optional[SpanFactory] = None


def get_span_factory() -> SpanFactory:
    """Get or create the global SpanFactory instance."""
    global _span_factory
    if _span_factory is None:
        _span_factory = SpanFactory()
    return _span_factory
