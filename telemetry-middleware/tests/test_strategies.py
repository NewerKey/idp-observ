"""
Thesis Hypothesis Verification: Correlation Strategy Comparison.
 
This test suite specifically contrasts the 'Standard' (Random) behavior 
against the 'Deterministic' (Hash-based) behavior to prove the validity 
of the proposed solution.
"""
import pytest
from app.schemas.span_factory import get_span_factory, reset_span_factory

# =============================================================================
# EXPERIMENT 1: PROVING DETERMINISTIC CORRELATION
# Hypothesis: Given the same Jira Key, the system MUST generate identical Trace IDs.
# =============================================================================
@pytest.mark.usefixtures("strategy_deterministic")
def test_hypothesis_deterministic_correlation(sample_jira_payload):
    """
    Verifies that the Deterministic strategy produces consistent Trace IDs
    across independent span creations for the same logical entity.
    """
    reset_span_factory()
    factory = get_span_factory()
    
    # Run 1: Process Jira Event "TEST-101"
    payload_a = {**sample_jira_payload, "issue": {"key": "TEST-101", "fields": {"project": {"key": "TEST"}}}}
    span_a, event_a = factory.create_span_from_webhook("jira", payload_a)
    trace_id_a = format(span_a.get_span_context().trace_id, '032x')
    factory.end_span_success(span_a)
    
    # Run 2: Process a completely new event for the SAME issue "TEST-101"
    # (Simulates a Git Push happening 2 hours later)
    span_b, event_b = factory.create_span_from_webhook("jira", payload_a)
    trace_id_b = format(span_b.get_span_context().trace_id, '032x')
    factory.end_span_success(span_b)
    
    print(f"\n[Deterministic] Run A: {trace_id_a}")
    print(f"[Deterministic] Run B: {trace_id_b}")
    
    # ASSERTION: The IDs must be IDENTICAL
    assert trace_id_a == trace_id_b, "Hypothesis Failed: Deterministic strategy produced different IDs."
    assert trace_id_a != "00000000000000000000000000000000", "Error: Trace ID was No-Op (Zero)."


# =============================================================================
# EXPERIMENT 2: PROVING STANDARD BEHAVIOR (BASELINE)
# Hypothesis: Given the same Jira Key, the 'Standard' strategy should behave 
# like vanilla OpenTelemetry and produce RANDOM (different) Trace IDs.
# =============================================================================
@pytest.mark.usefixtures("strategy_standard")
def test_hypothesis_standard_randomness(sample_jira_payload):
    """
    Verifies that the Standard strategy behaves randomly, establishing a 
    baseline for comparison. This proves that without the proposed solution,
    traces would be disconnected.
    """
    reset_span_factory()
    factory = get_span_factory()
    
    # Run 1: Process Jira Event "TEST-101"
    payload_a = {**sample_jira_payload, "issue": {"key": "TEST-101", "fields": {"project": {"key": "TEST"}}}}
    span_a, event_a = factory.create_span_from_webhook("jira", payload_a)
    trace_id_a = format(span_a.get_span_context().trace_id, '032x')
    factory.end_span_success(span_a)
    
    # Run 2: Process same event again
    span_b, event_b = factory.create_span_from_webhook("jira", payload_a)
    trace_id_b = format(span_b.get_span_context().trace_id, '032x')
    factory.end_span_success(span_b)
    
    print(f"\n[Standard] Run A: {trace_id_a}")
    print(f"[Standard] Run B: {trace_id_b}")
    
    # ASSERTION: The IDs must be DIFFERENT (Random)
    assert trace_id_a != trace_id_b, "Hypothesis Failed: Standard strategy accidentally collided."
    assert trace_id_a != "00000000000000000000000000000000", "Error: Trace ID was No-Op (Zero)."