"""
Span Factory - Creates OpenTelemetry spans from UnifiedEvents
- Implements "Standard-First" Semantic Conventions
- Adds Experimental Control Logic (Standard vs. Deterministic)
"""

import logging
import os
import uuid
from typing import Tuple, Optional, Any, Dict

# OpenTelemetry imports
from opentelemetry import trace, context
from opentelemetry.trace import (
    Span, Status, StatusCode, SpanKind
)

from app.id_generator import current_ids

# Local imports
from app.schemas.unified_schema import UnifiedEvent
from app.schemas.mappers import (
    map_jira_event,
    map_gitlab_push_event,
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

        # Log the strategy once at startup to verify the ENV is being read
        self.strategy = os.getenv("CORRELATION_STRATEGY", "deterministic").lower()
        logger.info(f"🛠️ SpanFactory initialized with Strategy: {self.strategy}")
    
    def create_span_from_event(self, event: UnifiedEvent) -> Span:
        span_name = f"{event.source.value}.{event.event_type.value}"
        
        trace_id_int = None
        span_id_int = None

        # Ensure strategy is checked correctly every time
        active_strategy = os.getenv("CORRELATION_STRATEGY", "deterministic").lower()
        
        # DEBUG logging
        logger.debug(f"🔍 Strategy: {active_strategy}, Event trace_id: {event.trace_id}, Event span_id: {event.span_id}")
        
        if active_strategy == "deterministic" and event.trace_id and event.span_id:
            # EXPERIMENTAL GROUP: Use Deterministic Correlation
            try:
                trace_id_int = int(event.trace_id, 16)
                span_id_int = int(event.span_id, 16)
                logger.debug(f"🔍 Converted to int - trace: {trace_id_int}, span: {span_id_int}")
            except (ValueError, TypeError) as e:
                logger.error(f"❌ Failed to convert IDs: {e}")
                trace_id_int = None
                span_id_int = None
        else:
            # CONTROL GROUP: Standard random behavior
            # We explicitly pass None so DeterministicIdGenerator falls back to random
            trace_id_int = None
            span_id_int = None
            logger.debug(f"🔍 Using random IDs (control group or missing Jira key)")

        # CRITICAL FIX: Check for None explicitly, not truthy value
        token = None
        if trace_id_int is not None and span_id_int is not None:
            token = current_ids.set((trace_id_int, span_id_int))
            logger.debug(f"✅ Set deterministic IDs in context")
        else:
            logger.debug(f"⚠️ NOT setting context (will use random IDs)")
        
        try:
            span = self.tracer.start_span(
                name=span_name,
                kind=SpanKind.SERVER,
                start_time=int(event.timestamp.timestamp() * 1e9) if event.timestamp else None,
            )
            
            # DEBUG: Log actual Trace ID created
            actual_trace_id = format(span.get_span_context().trace_id, '032x')
            logger.debug(f"🔍 Created span with Trace ID: {actual_trace_id}")
            
            self._apply_semantic_conventions(span, event)
            return span
        finally:
            if token:
                current_ids.reset(token)
    
    def _apply_semantic_conventions(self, span: Span, event: UnifiedEvent) -> None:
        """
        Maps UnifiedEvent to OpenTelemetry Attributes.
        Strategy: Standard Conventions > Custom Workflow Attributes
        """
        
        # === A. CORE IDENTITY ===
        # Use standard service.namespace for Project grouping
        if event.project:
            span.set_attribute("service.namespace", event.project)
        
        # === B. GIT SEMANTIC CONVENTIONS (git.*) ===
        if event.commit_sha:
            span.set_attribute("git.commit.sha", event.commit_sha)
            span.set_attribute("git.commit.short", event.commit_sha[:8])
            
        if event.ref:
            span.set_attribute("git.ref.name", event.ref)
            # Helper logic to extract friendly branch names
            if event.ref.startswith("refs/heads/"):
                span.set_attribute("git.branch", event.ref.replace("refs/heads/", ""))
            elif event.ref.startswith("refs/tags/"):
                span.set_attribute("git.tag", event.ref.replace("refs/tags/", ""))
            
        # === C. CI/CD SEMANTIC CONVENTIONS (cicd.*) ===
        if event.pipeline_id:
            span.set_attribute("cicd.pipeline.run.id", str(event.pipeline_id))
        
        if event.environment:
            span.set_attribute("deployment.environment", event.environment)
            
        # Map Status to Standard Result & OTel Status Code
        # This ensures red/green visualization in backends
        if event.status:
            normalized_status = event.status.lower()
            if normalized_status in ["success", "done", "passed"]:
                span.set_attribute("cicd.pipeline.result", "success")
                span.set_status(Status(StatusCode.OK))
            elif normalized_status in ["failed", "canceled", "error"]:
                span.set_attribute("cicd.pipeline.result", "failure")
                span.set_status(Status(StatusCode.ERROR))
            
        # === D. CUSTOM BUSINESS CONTEXT (workflow.*) ===
        # Attributes that have no standard equivalent yet
        if event.jira_key:
            span.set_attribute("workflow.jira_key", event.jira_key)
        
        span.set_attribute("workflow.event_type", event.event_type.value)
        span.set_attribute("workflow.source", event.source.value)
        span.set_attribute("workflow.status", event.status or "unknown")
        
        if event.previous_status:
            span.set_attribute("workflow.previous_status", event.previous_status)
        
        if event.user:
            span.set_attribute("enduser.id", event.user)  # Standard
            span.set_attribute("workflow.user", event.user) # Custom redundancy
    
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
        elif object_kind == "pipeline":
            return map_gitlab_pipeline_event(payload)
        elif object_kind == "deployment":
            return map_gitlab_deployment_event(payload)
        else:
            logger.warning(f"Unknown GitLab object_kind: {object_kind}, trying push mapper")
            return map_gitlab_push_event(payload)
    
    def create_span_from_webhook(self, source: str, payload: dict) -> Tuple[Optional[Span], Optional[UnifiedEvent]]:
        """Create span from webhook payload."""
        event: Optional[UnifiedEvent] = None
        
        if source == "jira":
            event = map_jira_event(payload)
        elif source == "gitlab":
            event = self._map_gitlab_payload(payload)
        else:
            raise ValueError(f"Unknown source: {source}")
        
        if event is None or not event.jira_key:
            logger.info(f"🚫 Dropping {source} event: No Jira key found. Processing halted.")
            return None, None
        
        span = self.create_span_from_event(event)
        
        # Add high-level events for debugging trace flow
        add_span_event(span, "event.mapped", {"event.type": event.event_type.value})
        add_span_event(span, "correlation.success", {
            "jira.key": event.jira_key, 
            "strategy": os.getenv("CORRELATION_STRATEGY", "unknown")
        })  
            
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