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
        """CORE THESIS VALIDATION: Same input → Same output"""
        trace_id_1 = generate_trace_id("TEST-42")
        trace_id_2 = generate_trace_id("TEST-42")
        
        assert trace_id_1 == trace_id_2, "Deterministic hashing failed"
        assert len(trace_id_1) == 32, "Trace ID must be 32 hex chars (128-bit)"
        print(f"Deterministic: TEST-42 → {trace_id_1}")

    
    def test_different_jira_keys_produce_different_trace_ids(self):
        """Different Jira keys must produce different Trace IDs."""
        trace_id_42 = generate_trace_id("TEST-42")
        trace_id_43 = generate_trace_id("TEST-43")
        trace_id_99 = generate_trace_id("TEST-99")
        
        assert trace_id_42 != trace_id_43
        assert trace_id_42 != trace_id_99
        assert trace_id_43 != trace_id_99
        print(f"Different keys have different IDs")

    def test_hash_is_deterministic_not_random(self):
        """Test that hash is deterministic, not specific value."""
        trace_id_1 = generate_trace_id("TEST-42")
        trace_id_2 = generate_trace_id("TEST-42")
    
        assert trace_id_1 == trace_id_2
        assert len(trace_id_1) == 32
        print(f"✅ Deterministic: {trace_id_1}")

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
    
    def test_case_insensitivity(self):
        """
        Robustness Check: Trace IDs should be CASE-INSENSITIVE.
        TEST-42 and test-42 should link to the same trace.
        """
        trace_id_upper = generate_trace_id("TEST-42")
        trace_id_lower = generate_trace_id("test-42")

        assert trace_id_upper == trace_id_lower, "System should handle case variations gracefully"

    def test_trace_id_is_keyed_not_just_hashed(self, monkeypatch):
        """
        SECURITY HARDENING: Trace IDs must depend on a secret (HMAC), not just
        the Jira key. Changing the secret must change the Trace ID for the same
        key — otherwise it's a plain hash and guessable from the key alone.
        """
        monkeypatch.setenv("TRACE_ID_HMAC_SECRET", "secret-one")
        trace_id_secret_one = generate_trace_id("TEST-42")

        monkeypatch.setenv("TRACE_ID_HMAC_SECRET", "secret-two")
        trace_id_secret_two = generate_trace_id("TEST-42")

        assert trace_id_secret_one != trace_id_secret_two, \
            "Trace ID must be keyed — same Jira key, different secret, must hash differently"


# Span ID Generation Tests (Kept as is)
@pytest.mark.unit
class TestSpanIDGeneration:
    def test_span_ids_are_unique(self):
        span_ids = [generate_span_id() for _ in range(100)]
        unique_ids = set(span_ids)
        assert len(unique_ids) == 100

    def test_span_id_format(self):
        span_id = generate_span_id()
        assert len(span_id) == 16
        assert all(c in "0123456789abcdef" for c in span_id)


# Jira Key Extraction Tests

@pytest.mark.unit
class TestJiraKeyExtraction:
    """Test Jira key extraction from various webhook sources."""
    
    def test_extract_from_jira_payload(self):
        payload = {"issue": {"key": "PROJ-123"}}
        assert extract_jira_key(payload, "jira") == "PROJ-123"

    def test_extract_from_gitlab_branch_name(self):
        payload = {"ref": "refs/heads/TEST-42-new-feature"}
        assert extract_jira_key(payload, "gitlab") == "TEST-42"
    
    def test_extract_from_gitlab_commit_message(self):
        payload = {"commits": [{"message": "[TEST-42] Fix critical bug"}]}
        assert extract_jira_key(payload, "gitlab") == "TEST-42"
    
    def test_extract_mixed_case(self):
        payload = {"ref": "refs/heads/test-42-feature"}
        key = extract_jira_key(payload, "gitlab")
        # Assuming we allow it now:
        assert key == "TEST-42", f"Expected uppercase normalization, got {key}"

# Regex Pattern Validation Tests

@pytest.mark.unit
class TestJiraKeyPattern:
    """Test the Jira key regex pattern."""
    
    def test_valid_jira_keys(self):
        valid_keys = ["TEST-42", "PROJ-123", "ABC-1"]
        for key in valid_keys:
            assert JIRA_KEY_PATTERN.search(key) is not None
    
    def test_invalid_jira_keys(self):
        """Test regex rejects invalid formats."""
        invalid_keys = [
            "TEST123",       # Missing hyphen
            "TEST-",        # Missing number
            "-42",          # Missing project
            "123-456",      # All numbers
        ]
        
        # Removed "test-42" from invalid list because we support case-insensitivity now
        
        for key in invalid_keys:
            match = JIRA_KEY_PATTERN.search(key)
            assert match is None, f"Pattern should NOT match: {key}"