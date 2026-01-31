"""
Thesis Hypothesis Verification: Correlation Strategy Comparison.

This test suite contrasts the 'Standard' (Random) behavior against the 
'Deterministic' (Hash-based) behavior.

It validates the core thesis:
1. Standard Strategy -> Random IDs -> Disconnected Traces -> Metric Failure.
2. Deterministic Strategy -> Identical IDs -> Unified Traces -> Metric Success.
"""
import pytest
from app.schemas.span_factory import get_span_factory, reset_span_factory
from app.services.state_manager import get_state_manager
from app.schemas.mappers import map_gitlab_push_event

# =============================================================================
# EXPERIMENT 1: PROVING DETERMINISTIC CORRELATION (THE SOLUTION)
# Hypothesis: Given the same Jira Key, different systems (Jira & GitLab)
# MUST generate identical Trace IDs, enabling Lead Time calculation.
# =============================================================================
@pytest.mark.usefixtures("strategy_deterministic")
def test_hypothesis_deterministic_correlation(sample_jira_payload, sample_gitlab_push_payload):
    """
    Verifies that the Deterministic strategy produces consistent Trace IDs
    across independent span creations for the same logical entity.
    """
    reset_span_factory()
    factory = get_span_factory()
    state_manager = get_state_manager()
    
    # Shared Business Key
    jira_key = "THESIS-101"
    
    # --- Run 1: Jira Event (The Plan) ---
    jira_payload = {**sample_jira_payload, "issue": {"key": jira_key}}
    span_a, event_a = factory.create_span_from_webhook("jira", jira_payload)
    
    # FIX: Assert Span exists before accessing context (Pylance Fix)
    assert span_a is not None, "Jira span creation failed"
    assert event_a is not None
    
    trace_id_a = format(span_a.get_span_context().trace_id, '032x')
    factory.end_span_success(span_a)
    
    # Simulate saving state (as the processor would)
    state_manager.record_first_commit(jira_key, trace_id_a, event_a.timestamp)
    
    # --- Run 2: GitLab Push Event (The Code) ---
    # We simulate a completely different system event for the SAME Jira Key
    # to prove cross-platform correlation.
    gitlab_payload = {**sample_gitlab_push_payload, "commits": [{"message": f"[{jira_key}] Fix bug"}]}
    span_b, event_b = factory.create_span_from_webhook("gitlab", gitlab_payload)
    
    assert span_b is not None, "GitLab span creation failed"
    trace_id_b = format(span_b.get_span_context().trace_id, '032x')
    factory.end_span_success(span_b)
    
    print(f"\n[Deterministic] Jira Trace:   {trace_id_a}")
    print(f"[Deterministic] GitLab Trace: {trace_id_b}")
    
    # --- THESIS ASSERTIONS ---
    
    # 1. The Link: IDs must be IDENTICAL despite coming from different systems
    assert trace_id_a == trace_id_b, "Hypothesis Failed: Trace IDs should match in deterministic mode"
    
    # 2. The Value: We must be able to retrieve the start time using the second event's ID
    # This proves Lead Time can be calculated.
    start_time = state_manager.get_and_clear_commit_time(jira_key, trace_id_b)
    assert start_time is not None, "Metric Failure: Could not retrieve start time with matching ID"


# =============================================================================
# EXPERIMENT 2: PROVING STANDARD BEHAVIOR (THE BASELINE)
# Hypothesis: Without the proposed solution, traces are random and disconnected.
# Metrics cannot be calculated because the "Deployment" trace doesn't know the "Commit" trace.
# =============================================================================
@pytest.mark.usefixtures("strategy_standard")
def test_hypothesis_standard_randomness(sample_jira_payload, sample_gitlab_push_payload):
    """
    Verifies that the Standard strategy behaves randomly.
    This proves that in the 'Control Group', traces are severed.
    """
    reset_span_factory()
    factory = get_span_factory()
    state_manager = get_state_manager()
    
    # Shared Business Key
    jira_key = "THESIS-101"
    
    # --- Run 1: Jira Event ---
    jira_payload = {**sample_jira_payload, "issue": {"key": jira_key}}
    span_a, event_a = factory.create_span_from_webhook("jira", jira_payload)
    
    assert span_a is not None
    trace_id_a = format(span_a.get_span_context().trace_id, '032x')
    factory.end_span_success(span_a)
    
    # Record state using the FIRST trace ID
    state_manager.record_first_commit(jira_key, trace_id_a, event_a.timestamp) # type: ignore
    
    # --- Run 2: GitLab Push Event ---
    gitlab_payload = {**sample_gitlab_push_payload, "commits": [{"message": f"[{jira_key}] Fix bug"}]}
    span_b, _ = factory.create_span_from_webhook("gitlab", gitlab_payload)
    
    assert span_b is not None
    trace_id_b = format(span_b.get_span_context().trace_id, '032x')
    factory.end_span_success(span_b)
    
    print(f"\n[Standard] Jira Trace:   {trace_id_a}")
    print(f"[Standard] GitLab Trace: {trace_id_b}")
    
    # --- THESIS ASSERTIONS ---
    
    # 1. The Severed Trace: IDs must be DIFFERENT (Random)
    assert trace_id_a != trace_id_b, "Hypothesis Failed: Random strategy accidentally produced a collision"
    
    # 2. The Consequence: Metric calculation FAILS because IDs don't match
    # We try to look up the start time using the SECOND trace ID
    start_time = state_manager.get_and_clear_commit_time(jira_key, trace_id_b)
    assert start_time is None, "Control Group Error: Metric should have failed due to ID mismatch"