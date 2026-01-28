"""
Deterministic Trace Correlation Engine

This module implements the core thesis contribution: correlating events
from Jira and GitLab without traditional trace context propagation.
This deterministic approach means:
- Events from different systems automatically correlate
- No need to modify Jira or GitLab to pass trace context
- Same Jira issue key → Same TraceID → Linked spans

"""

import hashlib
import re
import uuid
import random
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# UPDATED PATTERN: Allows mixed case (e.g. test-123, PROJ-456)
# Developers often type lowercase in branches/commits.
JIRA_KEY_PATTERN = re.compile(r'\b([a-zA-Z][a-zA-Z0-9]+-\d+)\b')


# ============================================================
# STANDALONE FUNCTIONS (Functional Interface)
# ============================================================

def generate_trace_id(jira_key: Optional[str]) -> str:
    """
    Generate a deterministic TraceID from a Jira issue key.
    
    Algorithm: MD5(normalized_key) -> 32 hex chars (128-bit)
    Fallback: Random 128-bit hex if key is None (Standard behavior)
    """
    if not jira_key:
        # Fallback for non-correlated events (Control Group / Noise)
        return format(random.getrandbits(128), '032x')
        
    try:
        # THESIS CORE LOGIC: Normalization + Hashing
        # 1. Strip whitespace
        # 2. Lowercase (Robustness against human typing differences)
        normalized_key = jira_key.strip().lower()
        
        return hashlib.md5(normalized_key.encode("utf-8")).hexdigest()
    except Exception as e:
        logger.error(f"Failed to generate trace ID for {jira_key}: {e}")
        return format(random.getrandbits(128), '032x')


def generate_span_id() -> str:
    """Generate a unique SpanID for individual events."""
    # UUID4 is 128-bit, so taking the first 16 chars for 64-bit SpanID
    return uuid.uuid4().hex[:16]


def extract_jira_key(payload: dict, source: str) -> Optional[str]:
    """Extract Jira issue key from webhook payloads."""
    found_key = None
    if source == "jira":
        found_key = _extract_from_jira(payload)
    elif source == "gitlab":
        found_key = _extract_from_gitlab(payload)
    
    # Normalize the extracted key to Uppercase for display consistency
    # (The hash function handles the lowercase normalization for IDs internally)
    if found_key:
        return found_key.upper()
    return None


def _extract_from_jira(payload: dict) -> Optional[str]:
    """Extract Jira key directly from Jira webhook payload."""
    issue = payload.get("issue")
    if isinstance(issue, dict):
        return issue.get("key")
    return None


def _extract_from_gitlab(payload: dict) -> Optional[str]:
    """Extract Jira key from GitLab webhook payload in a robust way.
    Checks: Branch names, Commit messages, MR titles, Deployment refs.
    """
    candidates = []
    
    # 1. Branch reference (e.g., refs/heads/feature/TEST-42-login)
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
    
    # 5. Object attributes (Pipelines/MRs)
    obj_attrs = payload.get("object_attributes")
    if isinstance(obj_attrs, dict):
        candidates.append(obj_attrs.get("title", ""))
        candidates.append(obj_attrs.get("source_branch", ""))
        # Check nested commit in MR payload
        nested_commit = obj_attrs.get("last_commit") or obj_attrs.get("commit")
        if isinstance(nested_commit, dict):
            candidates.append(nested_commit.get("message", ""))
    
    # Scan all candidates for the pattern
    # We prioritize the first match found
    for text in candidates:
        if text and isinstance(text, str):
            match = JIRA_KEY_PATTERN.search(text)
            if match:
                return match.group(1)
    
    return None


# ============================================================
# CLASS WRAPPER (for backward compatibility)
# ============================================================

class CorrelationEngine:
    """
    Class wrapper for correlation functions.
    """
    def __init__(self):
        self.jira_key_pattern = JIRA_KEY_PATTERN
    
    def generate_trace_id(self, jira_key: str) -> str:
        return generate_trace_id(jira_key)
    
    def generate_span_id(self) -> str:
        return generate_span_id()
    
    def extract_jira_key(self, payload: dict, source: str) -> Optional[str]:
        return extract_jira_key(payload, source)