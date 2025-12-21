"""
Workflow State Manager

This module provides a simple in-memory store to track the state of
workflows across multiple, disconnected webhook events.

It is essential for calculating metrics like Lead Time for Change, which
require correlating a start event (e.g., first commit) with an end
event (e.g., deployment).
"""
import logging
from datetime import datetime
from typing import Optional, Dict

logger = logging.getLogger(__name__)

class WorkflowStateManager:
    """
    Manages the state of in-flight workflows.
    
    This implementation uses a simple in-memory dictionary. For a multi-node
    production system, this would be replaced with an external store
    like Redis or a database.
    """
    
    def __init__(self):
        # Key: jira_key (str), Value: timestamp (datetime)
        self._commit_times: Dict[str, datetime] = {}
        logger.info("WorkflowStateManager initialized")

    def record_first_commit(self, jira_key: str, timestamp: datetime):
        """
        Records the timestamp of the first commit for a given Jira key.
        
        If a time is already recorded for this key, it is NOT overwritten.
        This ensures we capture the true start of the work.
        """
        if jira_key not in self._commit_times:
            self._commit_times[jira_key] = timestamp
            logger.info(f"STATE: Recorded first commit for {jira_key} at {timestamp.isoformat()}")
        else:
            logger.info(f"STATE: First commit for {jira_key} already recorded. Ignoring new timestamp.")

    def get_and_clear_commit_time(self, jira_key: str) -> Optional[datetime]:
        """
        Retrieves the recorded commit time for a Jira key and then clears it.
        
        This is called when a workflow completes (e.g., on deployment) to
        calculate the lead time.
        """
        if jira_key in self._commit_times:
            commit_time = self._commit_times.pop(jira_key)
            logger.info(f"STATE: Retrieved and cleared commit time for {jira_key}.")
            return commit_time
        
        logger.warning(f"STATE: No commit time found for {jira_key}.")
        return None

# --- Singleton Pattern ---
_state_manager_instance: Optional[WorkflowStateManager] = None

def get_state_manager() -> WorkflowStateManager:
    """Gets the singleton instance of the WorkflowStateManager."""
    global _state_manager_instance
    if _state_manager_instance is None:
        _state_manager_instance = WorkflowStateManager()
    return _state_manager_instance
