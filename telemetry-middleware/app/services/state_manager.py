"""
Workflow State Manager

This module provides a simple in-memory store to track the state of
workflows across multiple, disconnected webhook events.

Added thread safety and debug/reset capabilities.
"""

import logging
import threading
from datetime import datetime
from typing import Optional, Dict, Any


logger = logging.getLogger(__name__)

class WorkflowStateManager:
    """
    Manages the state of in-flight workflows. Thread-safe implementation for background tasks. 
    
    This implementation uses a simple in-memory dictionary. For a multi-node
    production system, this would be replaced with an external store
    like Redis or a database.
    """
    
    def __init__(self):
        # Key: jira_key (str), Value: timestamp (datetime)
        self._commit_times: Dict[str, datetime] = {}
        self._lock = threading.Lock()
        logger.info("WorkflowStateManager initialized")

    def record_first_commit(self, jira_key: str, timestamp: datetime):
        """
        Records the timestamp of the first commit for a given Jira key.
        Thread-safe.
        """
        with self._lock:
            if jira_key not in self._commit_times:
                self._commit_times[jira_key] = timestamp
                logger.info(f"STATE: Recorded first commit for {jira_key} at {timestamp.isoformat()}")
            else:
                # Thesis Note: We deliberately ignore subsequent commits to measure
                # lead time from the "First Commit" (Start of work).
                logger.debug(f"STATE: First commit for {jira_key} already recorded. Ignoring.")


    def get_and_clear_commit_time(self, jira_key: str) -> Optional[datetime]:
        """
        Retrieves and clears the commit time for a Jira key.
        Thread-safe (Atomic pop).
        """
        with self._lock:
            if jira_key in self._commit_times:
                commit_time = self._commit_times.pop(jira_key)
                logger.info(f"STATE: Retrieved and cleared commit time for {jira_key}.")
                return commit_time
        
        logger.warning(f"STATE: No commit time found for {jira_key} (maybe it expired or wasn't captured?).")
        return None
    
    # --- New Utilities for Testing/Debugging ---

    def get_all_state(self) -> Dict[str, str]:
        """Returns a snapshot of current state (formatted as strings)."""
        with self._lock:
            return {k: v.isoformat() for k, v in self._commit_times.items()}

    def reset(self):
        """Clears all state. Useful for resetting experiments."""
        with self._lock:
            self._commit_times.clear()
            logger.warning("STATE: Workflow state manually reset.")


# --- Singleton Pattern ---
_state_manager_instance: Optional[WorkflowStateManager] = None

def get_state_manager() -> WorkflowStateManager:
    """Gets the singleton instance of the WorkflowStateManager."""
    global _state_manager_instance
    if _state_manager_instance is None:
        _state_manager_instance = WorkflowStateManager()
    return _state_manager_instance