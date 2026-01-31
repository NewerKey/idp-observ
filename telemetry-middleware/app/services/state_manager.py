"""
Workflow State Manager

This module provides a trace-aware in-memory store to track the state of
workflows across multiple webhook events within the SAME trace.

Requires Trace ID matching to ensure metrics are only
calculated when events belong to the same unified trace.
"""

import logging
import threading
from datetime import datetime
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

class WorkflowStateManager:
    """
    Manages the state of incoming workflows with trace correlation awareness.
    
    This implementation requires BOTH jira_key AND trace_id
    to ensure that commit and deployment events belong to the same trace.
    
    This enforces the thesis hypothesis: only unified traces (deterministic
    correlation) can successfully calculate cross-event metrics.
    """
    
    def __init__(self):
        # Data Structure:
        # {
        #   "PROJ-123": {
        #       "trace_id_1": datetime(2023, ...),
        #       "trace_id_2": datetime(2023, ...)
        #   }
        # }
        self._commit_times: Dict[str, Dict[str, datetime]] = {}
        self._lock = threading.Lock()
        logger.info("WorkflowStateManager initialized")

    def record_first_commit(self, jira_key: str, trace_id: str, timestamp: datetime):
        """
        Records the timestamp of the first commit for a given Jira key + Trace ID.
        Thread-safe.
        """
        with self._lock:
            # Initialize nested dict if this is first commit for this Jira key
            if jira_key not in self._commit_times:
                self._commit_times[jira_key] = {}
            
            # Store commit time indexed by trace_id
            if trace_id not in self._commit_times[jira_key]:
                self._commit_times[jira_key][trace_id] = timestamp
                logger.info(
                    f"STATE: Recorded first commit for {jira_key} "
                    f"(Trace: {trace_id[:8]}...) at {timestamp.isoformat()}"
                )
            else:
                # Multiple commits in same trace - keep first one (start of work)
                logger.debug(
                    f"STATE: First commit for {jira_key} in trace {trace_id[:8]}... "
                    f"already recorded. Ignoring."
                )

    def get_and_clear_commit_time(self, jira_key: str, trace_id: str) -> Optional[datetime]:
        """
        Retrieves and clears the commit time for a Jira key + Trace ID.
        
        Returns:
            datetime if found and Trace ID matches, None otherwise.
            
        CRITICAL THESIS LOGIC:
        This method ONLY returns a timestamp if the Trace ID matches.
        - Control group (Random IDs): Traces differ -> Returns None -> Metric Failed (Expected)
        - Experimental (Deterministic IDs): Traces match -> Returns Time -> Metric Success
        """
        with self._lock:
            # 1. Check if we know about this Jira Key at all
            if jira_key not in self._commit_times:
                logger.warning(
                    f"STATE: No commits recorded for {jira_key}. "
                    f"Cannot calculate Lead Time."
                )
                return None
            
            # 2. Check if the commit exists specifically for THIS Trace ID
            if trace_id not in self._commit_times[jira_key]:
                # This log proves the "Severed Trace" problem
                available_traces = list(self._commit_times[jira_key].keys())
                logger.warning(
                    f"STATE: Trace Mismatch for {jira_key}! "
                    f"Deployment Trace: {trace_id[:8]}... | "
                    f"Commit Traces: {[t[:8] + '...' for t in available_traces]}"
                )
                logger.info(
                    f"STATE: Metric calculation skipped due to disconnected traces "
                    f"(Expected behavior in Control Group)."
                )
                return None
            
            # 3. Success - Trace IDs match
            commit_time = self._commit_times[jira_key].pop(trace_id)
            
            # Cleanup
            if not self._commit_times[jira_key]:
                del self._commit_times[jira_key]
            
            logger.info(
                f"STATE: Match found for {jira_key} (Trace: {trace_id[:8]}...). "
                f"Lead Time calculation proceeding."
            )
            return commit_time

    def get_all_state(self) -> Dict[str, Any]:
        """
        Returns a snapshot of current state with trace information.
        Used by the /debug/state endpoint.
        """
        with self._lock:
            formatted_state = {}
            for jira_key, traces in self._commit_times.items():
                formatted_state[jira_key] = {
                    f"{trace_id[:8]}...": timestamp.isoformat()
                    for trace_id, timestamp in traces.items()
                }
            
            return {
                "count": sum(len(traces) for traces in self._commit_times.values()),
                "active_workflows": formatted_state
            }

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