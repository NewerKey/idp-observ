"""
Integration tests for end-to-end workflow validation.
Tests the complete pipeline: webhook → mapper → span → metrics.
"""
import pytest
from datetime import datetime, timezone, timedelta
from app.schemas.span_factory import get_span_factory, reset_span_factory
from app.services.state_manager import get_state_manager


@pytest.mark.integration
class TestEndToEndWorkflow:
    """Test complete happy path workflow."""
    
    @pytest.fixture(autouse=True)
    def reset_components(self):
        """Reset all singletons before each test."""
        reset_span_factory()
        get_state_manager().reset()
        yield
        # Cleanup after test
        get_state_manager().reset()
    
    def test_full_workflow_jira_to_deployment(
        self, 
        sample_jira_payload,
        sample_gitlab_push_payload,
        sample_gitlab_deployment_payload
    ):
        """
        CORE THESIS VALIDATION: Complete workflow from Jira → Commit → Deployment.
        Validates Lead Time calculation across asynchronous events.
        """
        factory = get_span_factory()
        state_mgr = get_state_manager()
        
        # Step 1: Jira issue created
        span1, event1 = factory.create_span_from_webhook("jira", sample_jira_payload)
        
        assert span1 is not None, "Jira span creation failed"
        assert event1 is not None, "Jira event mapping failed"
        assert event1.jira_key == "TEST-42"
        
        trace_id_jira = format(span1.get_span_context().trace_id, '032x')
        factory.end_span_success(span1)
        print(f"Step 1: Jira issue created (Trace ID: {trace_id_jira})")
        
        # Step 2: GitLab commit pushed
        commit_time = datetime.now(timezone.utc)
        sample_gitlab_push_payload["commits"][0]["timestamp"] = commit_time.isoformat()
        
        span2, event2 = factory.create_span_from_webhook("gitlab", sample_gitlab_push_payload)
        
        assert span2 is not None, "GitLab span creation failed"
        assert event2 is not None, "GitLab event mapping failed"
        assert event2.jira_key == "TEST-42"
        
        trace_id_gitlab = format(span2.get_span_context().trace_id, '032x')
        
        # CRITICAL VALIDATION: Same Trace ID (deterministic correlation)
        assert trace_id_jira == trace_id_gitlab, "Trace IDs don't match - correlation failed!"
        
        # Record commit in state manager (mimics webhooks.py logic)
        state_mgr.record_first_commit(event2.jira_key, commit_time)
        factory.end_span_success(span2)
        print(f"Step 2: Commit pushed (Same Trace ID: {trace_id_gitlab})")
        
        # Verify state stored
        state = state_mgr.get_all_state()
        assert "TEST-42" in state, "Commit time not recorded in state"
        
        # Step 3: Deployment completed (10 minutes later)
        deploy_time = commit_time + timedelta(minutes=10)
        sample_gitlab_deployment_payload["status_changed_at"] = \
            deploy_time.strftime("%Y-%m-%d %H:%M:%S +0000")
        
        span3, event3 = factory.create_span_from_webhook("gitlab", sample_gitlab_deployment_payload)
        
        assert span3 is not None, "Deployment span creation failed"
        assert event3 is not None, "Deployment event mapping failed"
        assert event3.jira_key == "TEST-42"
        
        trace_id_deploy = format(span3.get_span_context().trace_id, '032x')
        
        # CRITICAL VALIDATION: All 3 events share same Trace ID
        assert trace_id_jira == trace_id_deploy, "Deployment Trace ID doesn't match!"
        
        # Calculate Lead Time (mimics webhooks.py logic)
        retrieved_commit_time = state_mgr.get_and_clear_commit_time("TEST-42")
        assert retrieved_commit_time is not None, "Commit time not found in state"
        
        lead_time = (deploy_time - retrieved_commit_time).total_seconds()
        assert lead_time == 600, f"Expected 600s (10 min), got {lead_time}s"
        
        # Verify state cleared after retrieval
        state_after = state_mgr.get_all_state()
        assert "TEST-42" not in state_after, "State not cleared after deployment"
        
        factory.end_span_success(span3)
        print(f"Step 3: Deployment completed (Lead Time: {lead_time}s)")
        print(f"\n FULL WORKFLOW VALIDATED:")
        print(f"   - All 3 events share Trace ID: {trace_id_jira}")
        print(f"   - Lead Time calculated: {lead_time}s")
    
    def test_deterministic_correlation_across_events(
        self,
        sample_jira_payload,
        sample_gitlab_push_payload
    ):
        """
        Validate that events for same Jira issue share Trace ID.
        This is the CORE THESIS CONTRIBUTION.
        """
        factory = get_span_factory()
        
        # Create Jira event
        span1, event1 = factory.create_span_from_webhook("jira", sample_jira_payload)
        trace_id_1 = format(span1.get_span_context().trace_id, '032x')
        factory.end_span_success(span1)
        
        # Create GitLab event for same Jira issue
        span2, event2 = factory.create_span_from_webhook("gitlab", sample_gitlab_push_payload)
        trace_id_2 = format(span2.get_span_context().trace_id, '032x')
        factory.end_span_success(span2)
        
        # Both should have SAME Trace ID (deterministic correlation)
        assert trace_id_1 == trace_id_2, "Deterministic correlation failed!"
        assert trace_id_1 == event1.trace_id
        assert trace_id_2 == event2.trace_id
        
        print(f"Deterministic correlation verified: {trace_id_1}")
    
    def test_workflow_without_jira_key_rejected(self):
        """Events without Jira key should be dropped (not processed)."""
        factory = get_span_factory()
        
        payload_no_key = {
            "object_kind": "push",
            "ref": "refs/heads/hotfix-urgent",
            "commits": [{"message": "Quick fix"}]
        }
        
        span, event = factory.create_span_from_webhook("gitlab", payload_no_key)
        
        # Should return None for both (event dropped)
        assert span is None, "Span should be None for missing Jira key"
        assert event is None, "Event should be None for missing Jira key"
        
        print("Events without Jira key correctly rejected")
    
    def test_multiple_workflows_track_independently(
        self,
        sample_jira_payload,
        sample_gitlab_push_payload
    ):
        """Test that multiple Jira issues can be processed simultaneously."""
        factory = get_span_factory()
        state_mgr = get_state_manager()
        
        # Workflow 1: TEST-1
        payload1_jira = {**sample_jira_payload, "issue": {"key": "TEST-1", "fields": {"project": {"key": "TEST"}}}}
        payload1_gitlab = {**sample_gitlab_push_payload, "ref": "refs/heads/feature/TEST-1"}
        
        span1, event1 = factory.create_span_from_webhook("jira", payload1_jira)
        state_mgr.record_first_commit("TEST-1", datetime.now(timezone.utc))
        trace_id_1 = format(span1.get_span_context().trace_id, '032x')
        factory.end_span_success(span1)
        
        # Workflow 2: TEST-2
        payload2_jira = {**sample_jira_payload, "issue": {"key": "TEST-2", "fields": {"project": {"key": "TEST"}}}}
        payload2_gitlab = {**sample_gitlab_push_payload, "ref": "refs/heads/feature/TEST-2"}
        
        span2, event2 = factory.create_span_from_webhook("jira", payload2_jira)
        state_mgr.record_first_commit("TEST-2", datetime.now(timezone.utc))
        trace_id_2 = format(span2.get_span_context().trace_id, '032x')
        factory.end_span_success(span2)
        
        # Both workflows should be tracked independently
        state = state_mgr.get_all_state()
        assert len(state) == 2, f"Expected 2 workflows, found {len(state)}"
        assert "TEST-1" in state
        assert "TEST-2" in state
        
        # Different Trace IDs
        assert trace_id_1 != trace_id_2, "Different Jira keys should have different Trace IDs"
        
        print(f"Multiple workflows tracked independently")
        print(f"   TEST-1 Trace ID: {trace_id_1}")
        print(f"   TEST-2 Trace ID: {trace_id_2}")
