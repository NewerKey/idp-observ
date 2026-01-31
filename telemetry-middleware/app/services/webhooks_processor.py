"""
Webhook Event Processor

This module contains the core business logic for processing webhook events
from Jira and GitLab. It handles:

1. Trace correlation (deterministic vs. standard OpenTelemetry)
2. DORA metrics calculation (Lead Time, Deployment Frequency)
3. State management for cross-event metric computation
"""

import logging
from typing import Optional

from opentelemetry import context
from opentelemetry.trace import Span

from app.metrics import DEPLOYMENTS_COUNTER, LEAD_TIME_HISTOGRAM
from app.services.payload_service import save_payload
from app.schemas.span_factory import get_span_factory, add_span_event
from app.schemas.unified_schema import EventType, UnifiedEvent
from app.services.state_manager import get_state_manager

logger = logging.getLogger(__name__)


def _extract_trace_id(span: Span) -> str:
    """Extracts the Trace ID from the current span context."""
    return format(span.get_span_context().trace_id, '032x')

def _save_and_log_payload(span: Span, event_type: str, payload: dict) -> None:
    """Saves the payload and logs the event."""
    filename = save_payload(event_type, payload)
    add_span_event(span, "payload.saved", {"filename": filename})

def _handle_commit_event(event: UnifiedEvent, trace_id: str, state_manager) -> None:
    """
    Handle commit events by recording the first commit time.
    Enables LTC when deployment arrives with matching Trace ID.
    """
    if not event.jira_key:
        return
    
    state_manager.record_first_commit(
        jira_key=event.jira_key,
        trace_id=trace_id,
        timestamp=event.timestamp
    )
    logger.info(f"Recorded commit for {event.jira_key} in trace {trace_id[:8]}...")

def _handle_deployment_frequency(event: UnifiedEvent) -> None:
    """
    Records deployment frequency metric.
    It works for both control and experimental groups.
    """
    service = event.project or "unknown_service"
    status = event.status or "unknown_status"

    if status in ["success", "failed"]:
        DEPLOYMENTS_COUNTER.labels(
            service_name=service,
            status=status
        ).inc()
        logger.info(
            f"Deployment counter incremented for {service} "
            f"(status: {status})"
        )

def _calculate_lead_time(
    span: Span,
    event: UnifiedEvent,
    trace_id: str,
    state_manager
) -> None:
    """
    Calculates and records Lead Time for Change (LTC) metric.
    Only succeeds when commit and deployment share the same Trace ID (unified trace).
    """
    if not event.jira_key:
        return
    
    service = event.project or "unknown_project"

    commit_time = state_manager.get_and_clear_commit_time(
        jira_key=event.jira_key,
        trace_id=trace_id
    )

    if commit_time:
        # SUCCESS: Trace IDs match (unified trace)
        lead_time = (event.timestamp - commit_time).total_seconds()
        
        if lead_time >= 0:
            LEAD_TIME_HISTOGRAM.labels(
                service_name=service,
                jira_key=event.jira_key
            ).observe(lead_time)
            
            logger.info(
                f"METRIC CALCULATED: Lead Time for {event.jira_key} = "
                f"{lead_time:.1f}s ({lead_time/60:.2f} min) "
                f"[Trace: {trace_id[:8]}...]"
            )

            add_span_event(span, "metric.lead_time_calculated", {
                "lead_time_seconds": str(round(lead_time, 2)),
                "lead_time_minutes": str(round(lead_time/60, 2)),
                "jira_key": event.jira_key
            })
        else:
            logger.warning(
                f"Negative lead time for {event.jira_key}: {lead_time}s. "
                f"Lead Time not recorded."
            )
    else:
        # FAILURE: Trace ID mismatch or no commit recorded
        logger.warning(
            f"Metric failed: Cannot calculate Lead Time for {event.jira_key}. "
            f"Reason: No matching Trace ID found. "
            f"(Deployment Trace: {trace_id[:8]}...)."
        )
        add_span_event(span, "metric.lead_time_failed", {
            "reason": "trace_id_mismatch",
            "deployment_trace_id": trace_id[:8],
            "jira_key": event.jira_key
        })

def _handle_deployment_event(
    span: Span,
    event: UnifiedEvent,
    trace_id: str,
    state_manager
) -> None:
    """
    Handle deployment completion event.
    Records both Deployment Frequency and Lead Time metrics.
    """
    # Metric 1: Deployment Frequency (always succeeds)
    _handle_deployment_frequency(event)
    
    # Metric 2: Lead Time for Changes (only succeeds with unified traces)
    if event.status == "success":
        _calculate_lead_time(span, event, trace_id, state_manager)
    else:
        logger.debug(
            f"Deployment status is '{event.status}', not calculating LTC"
        )


# Main processor function
def process_webhook_event(
    source: str,
    payload: dict,
    event_type_prefix: str
) -> None:
    """
    Main entry point for webhook processing.
    """
    factory = get_span_factory()
    state_manager = get_state_manager()
    
    # Detach from any parent context
    token = context.attach(context.Context())
    span: Optional[Span] = None
    
    try:
        # Step 1: Create OpenTelemetry span from webhook
        span, event = factory.create_span_from_webhook(source, payload)
        
        if span is None or event is None:
            logger.info(f"{source.upper()} event ignored: Could not create span/event")
            return
        
        if not event.jira_key:
            logger.info(f"{source.upper()} event ignored: No Jira key found")
            return
        
        # Step 2: Extract Trace ID for correlation
        trace_id = _extract_trace_id(span)
        logger.debug(
            f"Processing {source.upper()} event: "
            f"Type={event.event_type.value}, "
            f"Jira={event.jira_key}, "
            f"Trace={trace_id[:8]}..."
        )
        
        # Step 3: Save payload for debugging
        _save_and_log_payload(
            span,
            f"{event_type_prefix}_{event.event_type.value}",
            payload
        )
        
        # Step 4: Route to event-specific handlers
        if source == "gitlab":
            if event.event_type == EventType.COMMIT_PUSHED:
                _handle_commit_event(event, trace_id, state_manager)
            
            elif event.event_type == EventType.DEPLOYMENT_COMPLETED:
                _handle_deployment_event(span, event, trace_id, state_manager)
            
            else:
                logger.debug(
                    f"GitLab event type {event.event_type.value} "
                    f"does not require DORA metrics processing"
                )
        
        # Step 5: Mark processing complete
        add_span_event(span, "processing.complete", {
            "source": source,
            "event_type": event.event_type.value,
            "jira_key": event.jira_key
        })
        factory.end_span_success(span)
        
        logger.info(
            f"Processed {source.upper()} event: "
            f"{event.event_type.value} for {event.jira_key}"
        )
        
    except Exception as e:
        logger.error(
            f"Background processing failed for {source.upper()}: {e}",
            exc_info=True
        )
        if span is not None:
            factory.end_span_error(span, e)
        
    finally:
        context.detach(token)