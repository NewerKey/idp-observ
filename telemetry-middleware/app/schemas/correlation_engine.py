"""
Deterministic Trace Correlation Engine

This module implements the core thesis contribution: correlating events
from Jira and GitLab without traditional trace context propagation.
"""

import hashlib
import hmac
import os
import re
import uuid
import random
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Allows mixed case (e.g. test-123, PROJ-456)
JIRA_KEY_PATTERN = re.compile(r'([a-zA-Z][a-zA-Z0-9]+-\d+)\b')


def generate_trace_id(jira_key: Optional[str]) -> str:
    """
    Generate a deterministic TraceID from a Jira issue key.
    Algorithm: HMAC-SHA256(secret, normalized_key), truncated to 32 hex chars
    (128-bit) to stay a valid OTel trace ID. Keying the hash (vs. plain MD5)
    means the ID can't be reconstructed by anyone who doesn't hold the secret.
    """
    if not jira_key:
        return format(random.getrandbits(128), '032x')

    try:
        secret = os.getenv("TRACE_ID_HMAC_SECRET", "trace_id_hmac_secret_change_me").encode("utf-8")
        normalized_key = jira_key.strip().lower()
        digest = hmac.new(secret, normalized_key.encode("utf-8"), hashlib.sha256).hexdigest()
        return digest[:32]
    except Exception as e:
        logger.error(f"Failed to generate trace ID for {jira_key}: {e}")
        return format(random.getrandbits(128), '032x')


def generate_span_id() -> str:
    """Generate a unique SpanID for individual events (64-bit)."""
    return uuid.uuid4().hex[:16]


def extract_jira_key(payload: dict, source: str) -> Optional[str]:
    """Extract Jira issue key from webhook payloads."""
    found_key = None
    if source == "jira":
        found_key = _extract_from_jira(payload)
    elif source == "gitlab":
        found_key = _extract_from_gitlab(payload)
    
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
    
    # 5. Object attributes (Pipelines/MRs)
    obj_attrs = payload.get("object_attributes")
    if isinstance(obj_attrs, dict):
        candidates.append(obj_attrs.get("title", ""))
        candidates.append(obj_attrs.get("source_branch", ""))
        nested_commit = obj_attrs.get("last_commit") or obj_attrs.get("commit")
        if isinstance(nested_commit, dict):
            candidates.append(nested_commit.get("message", ""))
    
    for text in candidates:
        if text and isinstance(text, str):
            match = JIRA_KEY_PATTERN.search(text)
            if match:
                return match.group(1)
    
    return None


class CorrelationEngine:
    """Class wrapper for correlation functions."""
    def __init__(self):
        self.jira_key_pattern = JIRA_KEY_PATTERN
    
    def generate_trace_id(self, jira_key: str) -> str:
        return generate_trace_id(jira_key)
    
    def generate_span_id(self) -> str:
        return generate_span_id()
    
    def extract_jira_key(self, payload: dict, source: str) -> Optional[str]:
        return extract_jira_key(payload, source)