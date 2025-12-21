"""
Span Factory - Creates OpenTelemetry spans from UnifiedEvents

TE-55: Refactored to handle SpanContext creation directly and add structured events.
"""

import logging
from typing import Tuple, Optional, Any, Dict

# OpenTelemetry imports
from opentelemetry import trace, context
from opentelemetry.trace import (
    Span, Status, StatusCode, SpanKind,
    SpanContext, TraceFlags, TraceState
)

# Local imports
from app.schemas.unified_schema import UnifiedEvent
from app.schemas.correlation_engine import CorrelationEngine
from app.schemas.mappers import (
    map_jira_event,
    map_gitlab_push_event,
    map_gitlab_mr_event,
    map_gitlab_pipeline_event,
    map_gitlab_deployment_event,
)

logger = logging.getLogger(__name__)


def add_span_event(span: Span, name: str, attributes: Optional[Dict[str, Any]] = None):
    """Adds a structured event (log) to a span."""
    if not attributes:
        attributes = {}
    safe_attributes = {k: str(v) if v is not None else "" for k, v in attributes.items()}
    span.add_event(name=name, attributes=safe_attributes)
    logger.info(f"EVENT: {name} | SpanID: {span.get_span_context().span_id:x} | {safe_attributes}")


_tracer: Optional[trace.Tracer] = None

def get_tracer() -> trace.Tracer:
    """Get or create the global tracer instance."""
    global _tracer
    if _tracer is None:
        _tracer = trace.get_tracer("telemetry-middleware", "1.0.0")
    return _tracer


class SpanFactory:
    """Factory for creating OpenTelemetry spans from UnifiedEvents."""
    
    def __init__(self):
        self.tracer = get_tracer()
        self.correlation_engine = CorrelationEngine()
    
    def create_span_from_event(self, event: UnifiedEvent) -> Span:
        """Creates an OpenTelemetry span from a UnifiedEvent."""
        span_name = f"{event.source.value}.{event.event_type.value}"
        
        # === CRITICAL FIX: Create SpanContext with proper TraceFlags ===
        span_context = SpanContext(
            trace_id=int(event.trace_id, 16),
            span_id=int(event.span_id, 16),
            is_remote=False,
            trace_flags=TraceFlags(0x01),  # 0x01 = sampled
            trace_state=TraceState()
        )

        #Create a context with this span as a NON-RECORDING span
        # This sets the trace context without creating a fake parent
        ctx = trace.set_span_in_context(
            trace.NonRecordingSpan(span_context),
            context.get_current()
        )
        
        
        # Start the new span as a child of the remote context
        span = self.tracer.start_span(
            name=span_name,
            context=ctx,
            kind=SpanKind.SERVER,
            start_time=int(event.timestamp.timestamp() * 1e9) if event.timestamp else None,
        )
        
        self._add_standard_attributes(span, event)
        self._add_event_attributes(span, event)
        
        return span
    
    def _add_standard_attributes(self, span: Span, event: UnifiedEvent) -> None:
        """Add standard attributes present on all spans."""
        span.set_attribute("workflow.trace_id", event.trace_id)
        span.set_attribute("workflow.span_id", event.span_id)
        span.set_attribute("workflow.event_type", event.event_type.value)
        span.set_attribute("workflow.source", event.source.value)
        if event.jira_key:
            span.set_attribute("workflow.jira_key", event.jira_key)
        if event.project:
            span.set_attribute("workflow.project", event.project)
        if event.user:
            span.set_attribute("workflow.user", event.user)
        if event.timestamp:
            span.set_attribute("workflow.timestamp", event.timestamp.isoformat())
        if event.received_at:
            span.set_attribute("workflow.received_at", event.received_at.isoformat())
    
    def _add_event_attributes(self, span: Span, event: UnifiedEvent) -> None:
        """Add event-type-specific attributes."""
        if event.ref:
            span.set_attribute("git.ref", event.ref)
            if event.ref.startswith("refs/heads/"):
                span.set_attribute("git.branch", event.ref.replace("refs/heads/", ""))
            elif event.ref.startswith("refs/tags/"):
                span.set_attribute("git.tag", event.ref.replace("refs/tags/", ""))
        if event.commit_sha:
            span.set_attribute("git.commit.sha", event.commit_sha)
            span.set_attribute("git.commit.short", event.commit_sha[:8])
        if event.pipeline_id:
            span.set_attribute("ci.pipeline.id", str(event.pipeline_id))
        if event.environment:
            span.set_attribute("deployment.environment", event.environment)
        if event.status:
            span.set_attribute("workflow.status", event.status)
        if event.previous_status:
            span.set_attribute("workflow.previous_status", event.previous_status)
    
    def end_span_success(self, span: Span) -> None:
        """End span with success status."""
        span.set_status(Status(StatusCode.OK))
        span.end()
        logger.debug("Span ended successfully")
    
    def end_span_error(self, span: Span, error: Exception) -> None:
        """End span with error status."""
        span.set_status(Status(StatusCode.ERROR, str(error)))
        span.record_exception(error)
        span.end()
        logger.debug(f"Span ended with error: {error}")
    
    def _map_gitlab_payload(self, payload: dict) -> Optional[UnifiedEvent]:
        """Map GitLab webhook payload to UnifiedEvent."""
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
            logger.warning(f"Unknown GitLab object_kind: {object_kind}, trying push mapper")
            return map_gitlab_push_event(payload)
    
    def create_span_from_webhook(self, source: str, payload: dict) -> Tuple[Span, UnifiedEvent]:
        """Create span from webhook payload."""
        event: Optional[UnifiedEvent] = None
        
        if source == "jira":
            event = map_jira_event(payload)
        elif source == "gitlab":
            event = self._map_gitlab_payload(payload)
        else:
            raise ValueError(f"Unknown source: {source}")
        
        if event is None:
            raise ValueError(f"Failed to map {source} payload to UnifiedEvent.")
        
        span = self.create_span_from_event(event)
        
        add_span_event(span, "event.mapped", {"event.type": event.event_type.value})
        
        if event.jira_key:
            add_span_event(span, "correlation.success", {"jira.key": event.jira_key, "trace.id": event.trace_id})
        else:
            add_span_event(span, "correlation.failed", {"reason": "Jira key not found in payload", "trace.id": event.trace_id})
            
        return span, event


_span_factory: Optional[SpanFactory] = None

def get_span_factory() -> SpanFactory:
    """Get or create the global SpanFactory instance."""
    global _span_factory
    if _span_factory is None:
        _span_factory = SpanFactory()
        logger.info("SpanFactory initialized")
    return _span_factory

def reset_span_factory() -> None:
    """Reset the global SpanFactory instance (for testing)."""
    global _span_factory
    _span_factory = None
