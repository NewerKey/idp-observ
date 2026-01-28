"""
Unit tests for the Correlation Engine.
Tests the core thesis contribution: deterministic trace correlation.
"""
import pytest
from app.schemas.correlation_engine import (
    generate_trace_id,
    generate_span_id,
    extract_jira_key,
    JIRA_KEY_PATTERN
)


# Deterministic Trace ID Tests

@pytest.mark.unit
class TestDeterministicTraceID:
    """Test that Trace IDs are deterministic based on Jira key."""
    
    def test_same_jira_key_produces_same_trace_id(self):
        """
        CORE THESIS VALIDATION: Same input → Same output
        This is the fundamental property that enables correlation.
        """
        trace_id_1 = generate_trace_id("TEST-123")
        trace_id_2 = generate_trace_id("TEST-123")
        
        assert trace_id_1 == trace_id_2, "Deterministic hashing failed"
        assert len(trace_id_1) == 32, "Trace ID must be 32 hex chars (128-bit)"
        print(f"Deterministic: TEST-123 → {trace_id_1}")
    
    def test_different_jira_keys_produce_different_trace_ids(self):
        """Different Jira keys must produce different Trace IDs."""
        trace_id_123 = generate_trace_id("TEST-123")
        trace_id_43 = generate_trace_id("TEST-43")
        trace_id_99 = generate_trace_id("TEST-99")
        
        assert trace_id_123 != trace_id_43
        assert trace_id_123 != trace_id_99
        assert trace_id_43 != trace_id_99
        print(f" Different keys produce different IDs")
    
    def test_known_hash_value_regression(self):
        """
        Regression test: Verify MD5 hash is stable.
        If this fails, the hashing algorithm changed (breaking change!).
        """
        trace_id = generate_trace_id("TEST-123")
        expected = "c160f8cc69a4f0bf2b0362752353d060"  # MD5("TEST-123")
        
        assert trace_id == expected, f"Hash changed! Expected {expected}, got {trace_id}"
        print(f"Hash stable: TEST-123 → {expected}")
    
    def test_none_jira_key_produces_random_trace_id(self):
        """
        Fallback behavior: None → random Trace ID (control group).
        This ensures the system doesn't crash on missing Jira keys.
        """
        trace_id_1 = generate_trace_id(None)
        trace_id_2 = generate_trace_id(None)
        
        # Random IDs should be different
        assert trace_id_1 != trace_id_2, "Random IDs should not match"
        assert len(trace_id_1) == 32
        assert len(trace_id_2) == 32
        print(f"Fallback: None → Random IDs")
    
    def test_case_sensitivity(self):
        """Jira keys are case-sensitive in hash generation."""
        trace_id_upper = generate_trace_id("TEST-123")
        trace_id_lower = generate_trace_id("TEST-123")
        
        assert trace_id_upper != trace_id_lower
        print(f"Case-sensitive: TEST-123 ≠ TEST-123")


# Span ID Generation Tests

@pytest.mark.unit
class TestSpanIDGeneration:
    """Test Span ID generation (random, unique per event)."""
    
    def test_span_ids_are_unique(self):
        """Each Span ID must be unique (random generation)."""
        span_ids = [generate_span_id() for _ in range(100)]
        unique_ids = set(span_ids)
        
        assert len(unique_ids) == 100, f"Collision detected: {100 - len(unique_ids)} duplicates"
        print(f"Generated 100 unique Span IDs")
    
    def test_span_id_format(self):
        """Span IDs must be 16 hex characters (64-bit)."""
        span_id = generate_span_id()
        
        assert len(span_id) == 16, f"Span ID length is {len(span_id)}, expected 16"
        assert all(c in "0123456789abcdef" for c in span_id), "Span ID contains non-hex chars"
        print(f"Span ID format valid: {span_id}")


# Jira Key Extraction Tests

@pytest.mark.unit
class TestJiraKeyExtraction:
    """Test Jira key extraction from various webhook sources."""
    
    def test_extract_from_jira_payload(self):
        """Extract Jira key directly from Jira webhook."""
        payload = {
            "issue": {
                "key": "PROJ-123"
            }
        }
        
        jira_key = extract_jira_key(payload, "jira")
        assert jira_key == "PROJ-123"
        print(f"Extracted from Jira: {jira_key}")
    
    def test_extract_from_gitlab_branch_name(self):
        """Extract Jira key from GitLab branch reference."""
        payload = {
            "ref": "refs/heads/TEST-123-new-feature"
        }
        
        jira_key = extract_jira_key(payload, "gitlab")
        assert jira_key == "TEST-123"
        print(f"Extracted from branch: {jira_key}")
    
    def test_extract_from_gitlab_commit_message(self):
        """Extract Jira key from commit message."""
        payload = {
            "commits": [
                {"message": "[TEST-123] Fix critical bug"}
            ]
        }
        
        jira_key = extract_jira_key(payload, "gitlab")
        assert jira_key == "TEST-123"
        print(f"Extracted from commit: {jira_key}")
    
    def test_extract_from_merge_request_title(self):
        """Extract Jira key from MR title."""
        payload = {
            "object_kind": "merge_request",
            "object_attributes": {
                "title": "TEST-123: Implement new feature"
            }
        }
        
        jira_key = extract_jira_key(payload, "gitlab")
        assert jira_key == "TEST-123"
        print(f"Extracted from MR: {jira_key}")
    
    def test_extract_from_deployment_commit_title(self):
        """Extract Jira key from deployment commit title."""
        payload = {
            "object_kind": "deployment",
            "commit_title": "TEST-123: Deploy to production"
        }
        
        jira_key = extract_jira_key(payload, "gitlab")
        assert jira_key == "TEST-123"
        print(f"Extracted from deployment: {jira_key}")
    
    def test_no_jira_key_returns_none(self):
        """Payload without Jira key returns None (clean failure)."""
        payload = {
            "ref": "refs/heads/hotfix-urgent",
            "commits": [{"message": "Quick fix"}]
        }
        
        jira_key = extract_jira_key(payload, "gitlab")
        assert jira_key is None
        print(f" No Jira key → None")
    
    def test_multiple_jira_keys_returns_first(self):
        """If multiple Jira keys present, return first match."""
        payload = {
            "commits": [
                {"message": "TEST-123: Fix bug, also addresses TEST-43"}
            ]
        }
        
        jira_key = extract_jira_key(payload, "gitlab")
        assert jira_key == "TEST-123"  # First match
        print(f"Multiple keys → First: {jira_key}")


# Regex Pattern Validation Tests


@pytest.mark.unit
class TestJiraKeyPattern:
    """Test the Jira key regex pattern."""
    
    def test_valid_jira_keys(self):
        """Test regex matches valid Jira key formats."""
        valid_keys = [
            "TEST-123",
            "PROJ-123",
            "ABC-1",
            "XY-99999",
            "A1-5",
            "LONGPROJECT-12345"
        ]
        
        for key in valid_keys:
            match = JIRA_KEY_PATTERN.search(key)
            assert match is not None, f"Pattern should match: {key}"
            assert match.group(1) == key
        
        print(f"✅ All valid keys matched: {valid_keys}")
    
    def test_invalid_jira_keys(self):
        """Test regex rejects invalid formats."""
        invalid_keys = [
            "test-123",      # Lowercase project
            "TEST123",       # Missing hyphen
            "TEST-",        # Missing number
            "-42",          # Missing project
            "123-456",      # All numbers
            "T-5-3"         # Multiple hyphens
        ]
        
        for key in invalid_keys:
            match = JIRA_KEY_PATTERN.search(key)
            assert match is None, f"Pattern should NOT match: {key}"
        
        print(f"All invalid keys rejected: {invalid_keys}")
    
    def test_jira_key_in_sentence(self):
        """Test regex can find Jira key within text."""
        text = "This commit fixes TEST-123 and also improves performance"
        match = JIRA_KEY_PATTERN.search(text)
        
        assert match is not None
        assert match.group(1) == "TEST-123"
        print(f"Found in sentence: {match.group(1)}")