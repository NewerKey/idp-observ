"""
Integration tests for end-to-end workflow validation.
Tests the complete pipeline: webhook → mapper → span → metrics.
"""
import pytest
from datetime import datetime, timezone, timedelta
from app.schemas.span_factory import get_span_factory, reset_span_factory
from app.services.state_manager import get_state_manager

@pytest.mark.integration
@pytest.mark.usefixtures("strategy_deterministic") 
class TestEndToEndWorkflow:
    """Test complete happy path workflow using Deterministic Correlation."""
    
    @pytest.fixture(autouse=True)
    def reset_components(self):
        """Reset internal app state (singletons) before each test."""
        # Note: The OpenTelemetry reset is handled by 'strategy_deterministic' fixture
        reset_span_factory()
        get_state_manager().reset()
        yield
        get_state_manager().reset()
    
    def test_full_workflow_jira_to_deployment(
        self, 
        sample_jira_payload,
        sample_gitlab_push_payload,
        sample_gitlab_deployment_payload
    ):
        """
        CORE THESIS VALIDATION: Complete workflow from Jira → Commit → Deployment.
        """
        factory = get_span_factory()
        state_mgr = get_state_manager()
        jira_key = "TEST-42"
        
        # --- Step 1: Jira issue created ---
        span1, event1 = factory.create_span_from_webhook("jira", sample_jira_payload)
        
        # FIX: Assert existence to satisfy Pylance
        assert span1 is not None, "Jira span creation failed"
        assert event1 is not None, "Jira event mapping failed"
        assert event1.jira_key == jira_key
        
        trace_id_jira = format(span1.get_span_context().trace_id, '032x')
        
        # Verify valid ID (Not No-Op)
        assert trace_id_jira != "00000000000000000000000000000000", "Invalid No-Op Trace ID!"
        factory.end_span_success(span1)
        print(f"Step 1: Jira issue created (Trace: {trace_id_jira})")
        
        # --- Step 2: GitLab commit pushed ---
        commit_time = datetime.now(timezone.utc)
        # Update payload to match our test time
        sample_gitlab_push_payload["commits"][0]["timestamp"] = commit_time.isoformat()
        
        span2, event2 = factory.create_span_from_webhook("gitlab", sample_gitlab_push_payload)
        
        assert span2 is not None, "GitLab Push span creation failed"
        assert event2 is not None

        assert event2.jira_key is not None, "Jira Key extraction from GitLab Push failed"
        
        trace_id_gitlab = format(span2.get_span_context().trace_id, '032x')
        
        # CRITICAL: Deterministic Correlation Check
        assert trace_id_jira == trace_id_gitlab, "Correlation Failed: Trace IDs do not match."
        
        # Pass Trace ID to State Manager (The Judge)
        state_mgr.record_first_commit(event2.jira_key, trace_id_gitlab, commit_time)
        factory.end_span_success(span2)
        
        # --- Step 3: Deployment ---
        deploy_time = commit_time + timedelta(minutes=10)
        # Update payload to match our test time
        sample_gitlab_deployment_payload["status_changed_at"] = \
            deploy_time.strftime("%Y-%m-%d %H:%M:%S +0000")
        
        span3, event3 = factory.create_span_from_webhook("gitlab", sample_gitlab_deployment_payload)
        
        # FIX: Assert existence
        assert span3 is not None, "GitLab Deployment span creation failed"
        
        trace_id_deploy = format(span3.get_span_context().trace_id, '032x')
        
        # CRITICAL: Full Workflow Correlation Check
        assert trace_id_jira == trace_id_deploy, "Deployment disconnected from Jira Trace."
        
        # Pass Trace ID to retrieve Metric (Thesis Requirement)
        retrieved_commit_time = state_mgr.get_and_clear_commit_time(jira_key, trace_id_deploy)
        
        assert retrieved_commit_time is not None, "Metric Failure: State Manager rejected the Trace ID"
        
        lead_time = (deploy_time - retrieved_commit_time).total_seconds()
        assert lead_time == 600.0, f"Lead Time incorrect. Expected 600.0, got {lead_time}"
        
        factory.end_span_success(span3)

    def test_deterministic_correlation_across_events(
        self,
        sample_jira_payload,
        sample_gitlab_push_payload
    ):
        """Validate MD5 hashing consistency between different systems."""
        factory = get_span_factory()
        
        # Jira Event
        span1, event1 = factory.create_span_from_webhook("jira", sample_jira_payload)
        
        # FIX: Assert existence
        assert span1 is not None
        assert event1 is not None
        
        trace_id_1 = format(span1.get_span_context().trace_id, '032x')
        factory.end_span_success(span1)
        
        # GitLab Event (Same Key)
        span2, event2 = factory.create_span_from_webhook("gitlab", sample_gitlab_push_payload)
        
        # FIX: Assert existence
        assert span2 is not None
        
        trace_id_2 = format(span2.get_span_context().trace_id, '032x')
        factory.end_span_success(span2)
        
        # Assertions
        assert trace_id_1 != "00000000000000000000000000000000"
        assert trace_id_1 == trace_id_2
        assert trace_id_1 == event1.trace_id
        
    def test_multiple_workflows_track_independently(self, sample_jira_payload):
        """Test isolation between different Jira Keys."""
        factory = get_span_factory()
        
        # Workflow 1 (TEST-1)
        payload1 = {**sample_jira_payload, "issue": {"key": "TEST-1"}}
        span1, _ = factory.create_span_from_webhook("jira", payload1)
        
        # FIX: Assert existence
        assert span1 is not None
        
        trace_id_1 = format(span1.get_span_context().trace_id, '032x')
        factory.end_span_success(span1)
        
        # Workflow 2 (TEST-2)
        payload2 = {**sample_jira_payload, "issue": {"key": "TEST-2"}}
        span2, _ = factory.create_span_from_webhook("jira", payload2)
        
        # FIX: Assert existence
        assert span2 is not None
        
        trace_id_2 = format(span2.get_span_context().trace_id, '032x')
        factory.end_span_success(span2)
        
        # Assertions
        assert trace_id_1 != trace_id_2, "Different keys must have different IDs"

    def test_workflow_without_jira_key_rejected(self):
        """Events without Jira key should be dropped."""
        factory = get_span_factory()
        payload = {"object_kind": "push", "commits": [{"message": "No key here"}]}
        
        span, event = factory.create_span_from_webhook("gitlab", payload)
        
        assert span is None
        assert event is None