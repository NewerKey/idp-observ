"""
Span Factory - Creates OpenTelemetry spans from UnifiedEvents

This module is the bridge between the normalized data (UnifiedEvent)
and the OpenTelemetry SDK. It handles:
1. Deterministic Trace/Span ID injection (for the Thesis experiment).
2. Semantic Convention mapping (Standard Git/CI/CD attributes).
"""

import logging
import os
from typing import Tuple, Optional, Any, Dict

# OpenTelemetry imports
from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode, SpanKind

# Custom Context Management for ID Injection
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

# =============================================================================
# Global Helpers (Used by Processors)
# =============================================================================

def add_span_event(span: Span, name: str, attributes: Optional[Dict[str, Any]] = None):
    """
    Adds a structured event (log) to a span.
    Sanitizes attributes to ensure strings for OTel compatibility.
    """
    if not attributes:
        attributes = {}
    
    # Ensure all values are strings or simple types
    safe_attributes = {k: str(v) if v is not None else "" for k, v in attributes.items()}
    
    span.add_event(name=name, attributes=safe_attributes)
    
    # Log to console for immediate visibility during experiments
    logger.info(
        f"EVENT: {name} | "
        f"SpanID: {span.get_span_context().span_id:x} | "
        f"{safe_attributes}"
    )


# =============================================================================
# Span Factory
# =============================================================================

class SpanFactory:
    """Factory for creating OpenTelemetry spans from UnifiedEvents."""
    
    def __init__(self):
        self.tracer = trace.get_tracer("telemetry-middleware", "1.0.0")
        logger.info("SpanFactory initialized")

    def _get_active_strategy(self) -> str:
        """Fetch current strategy (allows runtime switching for experiments)."""
        return os.getenv("CORRELATION_STRATEGY", "deterministic").lower()

    def create_span_from_event(self, event: UnifiedEvent) -> Span:
        """
        Creates a span with either Deterministic or Random IDs based on strategy.
        """
        span_name = f"{event.source.value}.{event.event_type.value}"
        strategy = self._get_active_strategy()
        
        trace_id_int = None
        span_id_int = None

        # Logic: Deterministic vs Control Group
        if strategy == "deterministic" and event.trace_id and event.span_id:
            try:
                # Convert hex strings to integers for OTel SDK
                trace_id_int = int(event.trace_id, 16)
                span_id_int = int(event.span_id, 16)
                logger.debug(f"[Deterministic] Using TraceID: {event.trace_id}")
            except (ValueError, TypeError) as e:
                logger.error(f"ID Conversion Failed: {e}")
        else:
            logger.debug(f"[Control] Using standard random IDs")

        # Inject IDs into the custom ContextVar (current_ids)
        # This overrides the default IdGenerator in the TracerProvider
        token = None
        if trace_id_int is not None and span_id_int is not None:
            token = current_ids.set((trace_id_int, span_id_int))
        
        try:
            # Start the span
            # Note: We must explicitly set start_time to preserve the original event time
            span = self.tracer.start_span(
                name=span_name,
                kind=SpanKind.SERVER,
                start_time=int(event.timestamp.timestamp() * 1e9) if event.timestamp else None,
            )
            
            self._apply_semantic_conventions(span, event)
            return span
            
        finally:
            # CRITICAL: Clean up context to prevent ID leakage to subsequent requests
            if token:
                current_ids.reset(token)

    def _apply_semantic_conventions(self, span: Span, event: UnifiedEvent) -> None:
        """
        Maps UnifiedEvent fields to OpenTelemetry Semantic Conventions.
        Prioritizes standard names (git.*, cicd.*), falls back to custom (workflow.*).
        """
        # 1. Identity & Routing
        if event.project:
            span.set_attribute("service.namespace", event.project)
        if event.user:
            span.set_attribute("enduser.id", event.user)

        # 2. Git Attributes
        if event.commit_sha:
            span.set_attribute("git.commit.sha", event.commit_sha)
            span.set_attribute("git.commit.short", event.commit_sha[:8])
        if event.ref:
            span.set_attribute("git.ref.name", event.ref)
            if "refs/heads/" in event.ref:
                span.set_attribute("git.branch", event.ref.replace("refs/heads/", ""))
            elif "refs/tags/" in event.ref:
                span.set_attribute("git.tag", event.ref.replace("refs/tags/", ""))

        # 3. CI/CD & Status
        if event.pipeline_id:
            span.set_attribute("cicd.pipeline.run.id", str(event.pipeline_id))
        if event.environment:
            span.set_attribute("deployment.environment", event.environment)
        
        # Map status to OTel Status Code (Green/Red visualization)
        if event.status:
            status_lower = event.status.lower()
            if status_lower in ["success", "done", "passed"]:
                span.set_attribute("cicd.pipeline.result", "success")
                span.set_status(Status(StatusCode.OK))
            elif status_lower in ["failed", "canceled", "error"]:
                span.set_attribute("cicd.pipeline.result", "failure")
                span.set_status(Status(StatusCode.ERROR))

        # 4. Custom Workflow Attributes (Thesis specific)
        span.set_attribute("workflow.event_type", event.event_type.value)
        span.set_attribute("workflow.source", event.source.value)
        
        if event.jira_key:
            span.set_attribute("workflow.jira_key", event.jira_key)
        
    def end_span_success(self, span: Span) -> None:
        """End span with success status."""
        span.set_status(Status(StatusCode.OK))
        span.end()
    
    def end_span_error(self, span: Span, error: Exception) -> None:
        """End span with error status."""
        span.set_status(Status(StatusCode.ERROR, str(error)))
        span.record_exception(error)
        span.end()
    
    def _map_gitlab_payload(self, payload: dict) -> Optional[UnifiedEvent]:
        """Dispatch GitLab payloads to specific mappers."""
        object_kind = payload.get("object_kind", "")
        
        if object_kind == "push":
            return map_gitlab_push_event(payload)
        elif object_kind == "pipeline":
            return map_gitlab_pipeline_event(payload)
        elif object_kind == "deployment":
            return map_gitlab_deployment_event(payload)
        
        logger.warning(f"Unknown GitLab object_kind: '{object_kind}', defaulting to push mapper")
        return map_gitlab_push_event(payload)
    
    def create_span_from_webhook(self, source: str, payload: dict) -> Tuple[Optional[Span], Optional[UnifiedEvent]]:
        """
        Main Entry Point: Parses webhook -> Maps to Event -> Creates Span.
        """
        event: Optional[UnifiedEvent] = None
        
        try:
            if source == "jira":
                event = map_jira_event(payload)
            elif source == "gitlab":
                event = self._map_gitlab_payload(payload)
            else:
                raise ValueError(f"Unknown source: {source}")
        except Exception as e:
            logger.error(f"Mapping failed for {source}: {e}")
            return None, None
        
        # Filter: Only process events with Jira Keys (Thesis Requirement)
        if event is None or not event.jira_key:
            logger.info(f"Dropping {source} event: No Jira key found. Processing halted.")
            return None, None
        
        # Create the OpenTelemetry Span
        span = self.create_span_from_event(event)
        
        # Log correlation success for debugging
        add_span_event(span, "correlation.success", {
            "jira.key": event.jira_key, 
            "strategy": self._get_active_strategy(),
            "trace_id": event.trace_id[:8] + "..."
        })  
            
        return span, event


# =============================================================================
# Singleton Accessor
# =============================================================================

_span_factory: Optional[SpanFactory] = None

def get_span_factory() -> SpanFactory:
    """Get or create the global SpanFactory instance."""
    global _span_factory
    if _span_factory is None:
        _span_factory = SpanFactory()
    return _span_factory

def reset_span_factory():
    """
    Resets the singleton instance. 
    CRITICAL for tests to switch between Standard and Deterministic strategies.
    """
    global _span_factory
    _span_factory = None
    logger.info("SpanFactory singleton reset.")