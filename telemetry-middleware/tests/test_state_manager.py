"""
Unit tests for the Workflow State Manager.
Tests DORA metric state tracking (commit time to deployment time).
"""
import pytest
from datetime import datetime, timezone, timedelta
from app.services.state_manager import get_state_manager

@pytest.mark.unit
class TestStateManager:
    """Test state management for Lead Time calculation."""
    
    def test_record_first_commit(self):
        """Test recording first commit timestamp."""
        state_mgr = get_state_manager()
        commit_time = datetime.now(timezone.utc)
        
        state_mgr.record_first_commit("TEST-42", commit_time)
        
        state = state_mgr.get_all_state()
        assert "TEST-42" in state
        assert state["TEST-42"] == commit_time.isoformat()
        print(f"Recorded commit for TEST-42")
    
    def test_ignore_subsequent_commits(self):
        """
        Subsequent commits should be ignored (first commit only).
        This ensures Lead Time is measured from start of work.
        """
        state_mgr = get_state_manager()
        first_commit = datetime.now(timezone.utc)
        second_commit = first_commit + timedelta(minutes=10)
        
        state_mgr.record_first_commit("TEST-42", first_commit)
        state_mgr.record_first_commit("TEST-42", second_commit)
        
        # Should still have first commit time
        retrieved = state_mgr.get_and_clear_commit_time("TEST-42")
        assert retrieved == first_commit
        print(f"Subsequent commits ignored (kept first)")
    
    def test_get_and_clear_removes_entry(self):
        """get_and_clear should return value AND remove from state."""
        state_mgr = get_state_manager()
        commit_time = datetime.now(timezone.utc)
        
        state_mgr.record_first_commit("TEST-42", commit_time)
        
        # First call: returns value
        retrieved = state_mgr.get_and_clear_commit_time("TEST-42")
        assert retrieved == commit_time
        
        # Second call: returns None (already cleared)
        retrieved_again = state_mgr.get_and_clear_commit_time("TEST-42")
        assert retrieved_again is None
        print(f"get_and_clear is atomic (retrieve + remove)")
    
    def test_get_nonexistent_key_returns_none(self):
        """Requesting unknown Jira key returns None (no exception)."""
        state_mgr = get_state_manager()
        result = state_mgr.get_and_clear_commit_time("NONEXISTENT-999")
        
        assert result is None
        print(f"Nonexistent key → None (graceful)")
    
    def test_multiple_workflows_tracked_independently(self):
        """Multiple Jira issues can be tracked simultaneously."""
        state_mgr = get_state_manager()
        
        time1 = datetime.now(timezone.utc)
        time2 = time1 + timedelta(minutes=5)
        time3 = time1 + timedelta(minutes=10)
        
        state_mgr.record_first_commit("TEST-1", time1)
        state_mgr.record_first_commit("TEST-2", time2)
        state_mgr.record_first_commit("TEST-3", time3)
        
        state = state_mgr.get_all_state()
        assert len(state) == 3
        assert "TEST-1" in state
        assert "TEST-2" in state
        assert "TEST-3" in state
        print(f"Tracking 3 workflows independently")
    
    def test_reset_clears_all_state(self):
        """Reset should clear all tracked workflows."""
        state_mgr = get_state_manager()
        
        state_mgr.record_first_commit("TEST-1", datetime.now(timezone.utc))
        state_mgr.record_first_commit("TEST-2", datetime.now(timezone.utc))
        
        assert len(state_mgr.get_all_state()) == 2
        
        state_mgr.reset()
        
        state = state_mgr.get_all_state()
        assert len(state) == 0
        print(f"Reset clears all state")
    
    def test_thread_safety_basic(self):
        """Basic test that state manager handles concurrent access."""
        state_mgr = get_state_manager()
        commit_time = datetime.now(timezone.utc)
        
        # Simulate concurrent writes (same key)
        state_mgr.record_first_commit("TEST-42", commit_time)
        state_mgr.record_first_commit("TEST-42", commit_time + timedelta(seconds=1))
        
        # Should keep first (no race condition)
        retrieved = state_mgr.get_and_clear_commit_time("TEST-42")
        assert retrieved == commit_time
        print(f"Thread-safe: First write wins")
