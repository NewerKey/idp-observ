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

# Pattern matches Jira issue keys: PROJECT-NUMBER (e.g., TE-14, PROJ-123)
JIRA_KEY_PATTERN = re.compile(r'\b([A-Z][A-Z0-9]+-\d+)\b')


# ============================================================
# STANDALONE FUNCTIONS (for direct import)
# ============================================================

def generate_trace_id(jira_key: str) -> str:
    """
    Generate a deterministic TraceID from a Jira issue key.
    
    Uses MD5 hashing to produce a 128-bit (32 hex char) trace ID,
    which matches the OpenTelemetry TraceID specification.
    
    Args:
        jira_key: The Jira issue key (e.g., "TE-14")
        
    Returns:
        32-character hex string TraceID
        
    Example:
        >>> generate_trace_id("TE-14")
        'a374a8b8f6981c4b5e892d4af49d77d3'
    """
    return hashlib.md5(jira_key.encode()).hexdigest()


def generate_span_id() -> str:
    """
    Generate a unique SpanID for individual events.
    
    SpanIDs are 64-bit (16 hex chars) per OpenTelemetry spec.
    Each event within a trace gets its own unique SpanID.
    
    Returns:
        16-character hex string SpanID
    """
    return uuid.uuid4().hex[:16]


def extract_jira_key(payload: dict, source: str) -> Optional[str]:
    """
    Extract Jira issue key from webhook payloads.
    
    Supports extraction from:
    - Jira: Direct from issue.key field
    - GitLab: From branch names, commit messages, MR titles
    
    Args:
        payload: Raw webhook payload dictionary
        source: Either 'jira' or 'gitlab'
        
    Returns:
        Jira key string (e.g., "TE-14") or None if not found
    """
    if source == "jira":
        return _extract_from_jira(payload)
    elif source == "gitlab":
        return _extract_from_gitlab(payload)
    return None


def _extract_from_jira(payload: dict) -> Optional[str]:
    """Extract Jira key directly from Jira webhook payload."""
    return payload.get("issue", {}).get("key")


def _extract_from_gitlab(payload: dict) -> Optional[str]:
    """
    Extract Jira key from GitLab webhook payload.
    
    Searches in order:
    1. Branch name (ref field)
    2. Commit messages
    3. Merge request/commit title
    4. Deployment commit title
    """
    candidates = []
    
    # Branch reference: refs/heads/TE-14-feature-name
    ref = payload.get("ref", "")
    candidates.append(ref)
    
    # Commit messages in push events
    for commit in payload.get("commits", []):
        candidates.append(commit.get("message", ""))
        candidates.append(commit.get("title", ""))
    
    # Merge commit info (pipeline/MR events)
    commit = payload.get("commit", {})
    candidates.append(commit.get("message", ""))
    candidates.append(commit.get("title", ""))
    
    # Deployment hook commit title
    candidates.append(payload.get("commit_title", ""))
    
    # Object attributes (MR events)
    obj_attrs = payload.get("object_attributes", {})
    candidates.append(obj_attrs.get("title", ""))
    candidates.append(obj_attrs.get("source_branch", ""))
    
    # Merge request info (for pipeline events)
    mr = payload.get("merge_request", {})
    candidates.append(mr.get("title", ""))
    candidates.append(mr.get("source_branch", ""))
    
    # Find first match
    for text in candidates:
        if text:
            match = JIRA_KEY_PATTERN.search(text)
            if match:
                return match.group(1)
    
    return None


# ============================================================
# CLASS WRAPPER (for span_factory.py compatibility)
# ============================================================

class CorrelationEngine:
    """
    Class wrapper for correlation functions.
    
    Provides the same functionality as the standalone functions
    but in a class-based interface for use with SpanFactory.
    
    Example:
        engine = CorrelationEngine()
        trace_id = engine.generate_trace_id("TE-14")
        span_id = engine.generate_span_id()
    """
    
    def __init__(self):
        """Initialize the correlation engine."""
        self.jira_key_pattern = JIRA_KEY_PATTERN
    
    def generate_trace_id(self, jira_key: str) -> str:
        """
        Generate a deterministic TraceID from a Jira issue key.
        
        Args:
            jira_key: The Jira issue key (e.g., "TE-14")
            
        Returns:
            32-character hex string TraceID
        """
        return generate_trace_id(jira_key)
    
    def generate_span_id(self) -> str:
        """
        Generate a unique SpanID for individual events.
        
        Returns:
            16-character hex string SpanID
        """
        return generate_span_id()
    
    def extract_jira_key(self, payload: dict, source: str) -> Optional[str]:
        """
        Extract Jira issue key from webhook payloads.
        
        Args:
            payload: Raw webhook payload dictionary
            source: Either 'jira' or 'gitlab'
            
        Returns:
            Jira key string or None if not found
        """
        return extract_jira_key(payload, source)
    
    def correlate(self, payload: dict, source: str) -> tuple[Optional[str], str, str]:
        """
        Full correlation: extract key and generate IDs.
        
        Convenience method that performs the complete correlation
        workflow in a single call.
        
        Args:
            payload: Raw webhook payload
            source: 'jira' or 'gitlab'
            
        Returns:
            Tuple of (jira_key, trace_id, span_id)
            If no jira_key found, trace_id will be random
        """
        jira_key = self.extract_jira_key(payload, source)
        
        if jira_key:
            trace_id = self.generate_trace_id(jira_key)
        else:
            # Fallback to random trace ID if no Jira key found
            trace_id = uuid.uuid4().hex
        
        span_id = self.generate_span_id()
        
        return jira_key, trace_id, span_id
