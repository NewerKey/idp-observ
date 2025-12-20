"""
Deterministic Trace Correlation Engine

This module implements the core thesis contribution: correlating events
from Jira and GitLab without traditional trace context propagation.

Key Innovation:
    TraceID = MD5(JiraKey)
    
This deterministic approach means:
- Events from different systems automatically correlate
- No need to modify Jira or GitLab to pass trace context
- Same Jira issue key → Same TraceID → Linked spans

"""

import hashlib
import re
import uuid
from typing import Optional

# --- OpenTelemetry ---
from opentelemetry.trace import SpanContext, TraceFlags, TraceState

# Pattern matches Jira issue keys: PROJECT-NUMBER (e.g., TE-14, PROJ-123)
JIRA_KEY_PATTERN = re.compile(r'\b([A-Z][A-Z0-9]+-\d+)\b')


# ============================================================
# STANDALONE FUNCTIONS (for direct import)
# ============================================================

def generate_trace_id(jira_key: str) -> str:
    """Generate a deterministic TraceID from a Jira issue key."""
    return hashlib.md5(jira_key.encode()).hexdigest()


def generate_span_id() -> str:
    """Generate a unique SpanID for individual events."""
    return uuid.uuid4().hex[:16]


def extract_jira_key(payload: dict, source: str) -> Optional[str]:
    """Extract Jira issue key from webhook payloads."""
    if source == "jira":
        return _extract_from_jira(payload)
    elif source == "gitlab":
        return _extract_from_gitlab(payload)
    return None


def _extract_from_jira(payload: dict) -> Optional[str]:
    """Extract Jira key directly from Jira webhook payload."""
    issue = payload.get("issue")
    if isinstance(issue, dict):
        return issue.get("key")
    return None


def _extract_from_gitlab(payload: dict) -> Optional[str]:
    """Extract Jira key from GitLab webhook payload in a robust way."""
    candidates = []
    
    # 1. Branch reference
    ref = payload.get("ref")
    if ref:
        candidates.append(ref)
    
    # 2. Commit messages in push events
    commits = payload.get("commits")
    if isinstance(commits, list):
        for commit in commits:
            if isinstance(commit, dict):
                candidates.append(commit.get("message", ""))
                candidates.append(commit.get("title", ""))
    
    # 3. Top-level commit info
    commit = payload.get("commit")
    if isinstance(commit, dict):
        candidates.append(commit.get("message", ""))
        candidates.append(commit.get("title", ""))
    
    # 4. Deployment hook specific commit title
    commit_title = payload.get("commit_title")
    if commit_title:
        candidates.append(commit_title)
    
    # 5. Object attributes
    obj_attrs = payload.get("object_attributes")
    if isinstance(obj_attrs, dict):
        candidates.append(obj_attrs.get("title", ""))
        candidates.append(obj_attrs.get("source_branch", ""))
        nested_commit = obj_attrs.get("commit")
        if isinstance(nested_commit, dict):
            candidates.append(nested_commit.get("message", ""))

    # 6. Merge request info
    mr = payload.get("merge_request")
    if isinstance(mr, dict):
        candidates.append(mr.get("title", ""))
        candidates.append(mr.get("source_branch", ""))
    
    # Find first match
    for text in candidates:
        if text and isinstance(text, str):
            match = JIRA_KEY_PATTERN.search(text)
            if match:
                return match.group(1)
    
    return None


# ============================================================
# CLASS WRAPPER (for span_factory.py compatibility)
# ============================================================

class CorrelationEngine:
    """Class wrapper for correlation functions."""
    
    def __init__(self):
        """Initialize the correlation engine."""
        self.jira_key_pattern = JIRA_KEY_PATTERN
    
    def generate_trace_id(self, jira_key: str) -> str:
        """Generate a deterministic TraceID from a Jira issue key."""
        return generate_trace_id(jira_key)
    
    def generate_span_id(self) -> str:
        """Generate a unique SpanID for individual events."""
        return generate_span_id()
    
    def extract_jira_key(self, payload: dict, source: str) -> Optional[str]:
        """Extract Jira issue key from webhook payloads."""
        return extract_jira_key(payload, source)
    
    # --- NEW METHOD TO FIX THE ERROR ---
    def create_span_context(self, trace_id: str, span_id: str) -> SpanContext:
        """
        Create an OpenTelemetry SpanContext object.

        This is required to start a new span with a specific,
        deterministically generated TraceID.

        Args:
            trace_id: The 32-character hex TraceID.
            span_id: The 16-character hex SpanID.
            
        Returns:
            An OpenTelemetry SpanContext object.
        """
        return SpanContext(
            trace_id=int(trace_id, 16),
            span_id=int(span_id, 16),
            is_remote=True,  # Important: tells OTEL this context is from an external source
            trace_flags=TraceFlags.SAMPLED,
            trace_state=TraceState()
        )

    def correlate(self, payload: dict, source: str) -> tuple[Optional[str], str, str]:
        """Full correlation: extract key and generate IDs."""
        jira_key = self.extract_jira_key(payload, source)
        
        if jira_key:
            trace_id = self.generate_trace_id(jira_key)
        else:
            trace_id = uuid.uuid4().hex
        
        span_id = self.generate_span_id()
        
        return jira_key, trace_id, span_id
