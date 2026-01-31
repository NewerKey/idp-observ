"""
Unit tests for the Workflow State Manager.
Tests DORA metric state tracking with Trace Awareness.

This suite ensures that:
1. Commits are tracked by BOTH Jira Key and Trace ID.
2. Lead Time is only calculated if Trace IDs match (Thesis Requirement).
3. State is cleaned up correctly after retrieval.
"""
import pytest
from datetime import datetime, timezone, timedelta
from app.services.state_manager import get_state_manager

@pytest.mark.unit
class TestStateManager:
    """Test state management for Lead Time calculation."""
    
    def test_record_first_commit_success(self):
        """Test recording first commit with valid Trace ID."""
        state_mgr = get_state_manager()
        state_mgr.reset()
        
        commit_time = datetime.now(timezone.utc)
        trace_id = "trace_abc123"
        jira_key = "TEST-42"
        
        state_mgr.record_first_commit(jira_key, trace_id, commit_time)
        
        # Verify internal structure matches: { jira_key: { trace_id: timestamp } }
        state = state_mgr.get_all_state()
        active_workflows = state["active_workflows"]
        
        assert jira_key in active_workflows
        # Note: get_all_state formats trace IDs with "...", so we check partial match or key existence
        # For unit testing internal state, we can also check the raw dict if needed, 
        # but using the public API is safer.
        assert state["count"] == 1
        print(f"Recorded commit for {jira_key} with trace {trace_id}")

    def test_ignore_subsequent_commits_same_trace(self):
        """
        Subsequent commits on the SAME Trace ID should be ignored.
        Lead Time is measured from the *start* of work (first commit).
        """
        state_mgr = get_state_manager()
        state_mgr.reset()
        
        trace_id = "trace_same_flow"
        first_commit = datetime.now(timezone.utc)
        second_commit = first_commit + timedelta(minutes=10)
        
        # 1. Record First Commit
        state_mgr.record_first_commit("TEST-42", trace_id, first_commit)
        
        # 2. Record Second Commit (Same Trace)
        state_mgr.record_first_commit("TEST-42", trace_id, second_commit)
        
        # 3. Retrieve
        retrieved = state_mgr.get_and_clear_commit_time("TEST-42", trace_id)
        
        assert retrieved == first_commit
        print("Subsequent commits in same trace ignored (First Commit Wins)")

    def test_get_and_clear_removes_entry(self):
        """get_and_clear should return value AND remove it from state."""
        state_mgr = get_state_manager()
        state_mgr.reset()
        
        ts = datetime.now(timezone.utc)
        trace_id = "trace_atomic"
        
        state_mgr.record_first_commit("TEST-42", trace_id, ts)
        
        # First call: Returns value
        retrieved = state_mgr.get_and_clear_commit_time("TEST-42", trace_id)
        assert retrieved == ts
        
        # Second call: Returns None (already cleared)
        retrieved_again = state_mgr.get_and_clear_commit_time("TEST-42", trace_id)
        assert retrieved_again is None
        
        # Verify State is Empty
        state = state_mgr.get_all_state()
        assert state["count"] == 0
        print("get_and_clear is atomic (Retrieve + Delete)")

    def test_trace_mismatch_returns_none(self):
        """
        CRITICAL THESIS TEST:
        If Deployment Trace ID != Commit Trace ID, return None.
        This simulates the 'Control Group' behavior where traces are severed.
        """
        state_mgr = get_state_manager()
        state_mgr.reset()
        
        jira_key = "TEST-MISMATCH"
        commit_trace = "trace_commit_111"
        deploy_trace = "trace_deploy_222" # Different!
        
        # 1. Record Commit with Trace A
        state_mgr.record_first_commit(jira_key, commit_trace, datetime.now(timezone.utc))
        
        # 2. Try Retrieve with Trace B
        result = state_mgr.get_and_clear_commit_time(jira_key, deploy_trace)
        
        # 3. Assert Failure (Metric should NOT be calculated)
        assert result is None
        
        # 4. State should still hold the original commit (waiting for correct trace)
        state = state_mgr.get_all_state()
        assert state["count"] == 1
        print("Trace Mismatch = Metric Blocked (Thesis Validated)")

    def test_get_nonexistent_key_returns_none(self):
        """Requesting unknown Jira key returns None gracefully."""
        state_mgr = get_state_manager()
        state_mgr.reset()
        
        result = state_mgr.get_and_clear_commit_time("GHOST-999", "trace_any")
        assert result is None

    def test_multiple_workflows_tracked_independently(self):
        """Multiple Jira issues can be tracked simultaneously with unique traces."""
        state_mgr = get_state_manager()
        state_mgr.reset()
        
        ts = datetime.now(timezone.utc)
        
        state_mgr.record_first_commit("TEST-1", "trace_1", ts)
        state_mgr.record_first_commit("TEST-2", "trace_2", ts)
        state_mgr.record_first_commit("TEST-3", "trace_3", ts)
        
        state = state_mgr.get_all_state()
        assert state["count"] == 3
        
        # Verify we can retrieve one without affecting others
        state_mgr.get_and_clear_commit_time("TEST-2", "trace_2")
        
        state_after = state_mgr.get_all_state()
        assert state_after["count"] == 2
        assert "TEST-1" in state_after["active_workflows"]
        assert "TEST-3" in state_after["active_workflows"]
        print("Multiple independent workflows tracked successfully")

    def test_reset_clears_all_state(self):
        """Reset should clear all tracked workflows."""
        state_mgr = get_state_manager()
        
        state_mgr.record_first_commit("TEST-1", "t1", datetime.now(timezone.utc))
        state_mgr.record_first_commit("TEST-2", "t2", datetime.now(timezone.utc))
        
        assert state_mgr.get_all_state()["count"] == 2
        
        state_mgr.reset()
        
        assert state_mgr.get_all_state()["count"] == 0
        print("Reset cleared all state")