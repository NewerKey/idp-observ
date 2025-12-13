"""
Unified Signal Schemas Package

This package provides the core components for deterministic
trace correlation and unified event processing.

Modules:
    correlation_engine: TraceID generation and Jira key extraction
    unified_schema: UnifiedEvent data class and enums
    mappers: Payload transformation functions
"""

from .correlation_engine import (
    generate_trace_id,
    generate_span_id,
    extract_jira_key,
    JIRA_KEY_PATTERN,
)

from .unified_schema import (
    UnifiedEvent,
    EventType,
    EventSource,
)

from .mappers import (
    map_jira_event,
    map_gitlab_push_event,
    map_gitlab_mr_event,
    map_gitlab_pipeline_event,
    map_gitlab_deployment_event,
)

__all__ = [
    # Correlation Engine
    "generate_trace_id",
    "generate_span_id",
    "extract_jira_key",
    "JIRA_KEY_PATTERN",
    # Schema
    "UnifiedEvent",
    "EventType",
    "EventSource",
    # Mappers
    "map_jira_event",
    "map_gitlab_push_event",
    "map_gitlab_mr_event",
    "map_gitlab_pipeline_event",
    "map_gitlab_deployment_event",
]
