#!/usr/bin/env python3
"""
Test script for the Correlation Engine

Run from project root:
    python tests/test_correlation.py
    
Or:
    pytest tests/test_correlation.py -v
"""

import sys
from pathlib import Path

# Add project root to path for imports
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from app.schemas.correlation_engine import (
    generate_trace_id,
    generate_span_id,
    extract_jira_key,
    CorrelationEngine,
    JIRA_KEY_PATTERN,
)


def test_deterministic_trace_id():
    """TraceID should be deterministic - same input = same output."""
    trace_id_1 = generate_trace_id("TE-14")
    trace_id_2 = generate_trace_id("TE-14")
    
    assert trace_id_1 == trace_id_2, "Same Jira key should produce same TraceID"
    assert trace_id_1 == "a374a8b8f6981c4b5e892d4af49d77d3", "Known hash for TE-14"
    print(f"✅ Deterministic: generate_trace_id('TE-14') = {trace_id_1}")


def test_different_keys_different_traces():
    """Different Jira keys should produce different TraceIDs."""
    trace_id_14 = generate_trace_id("TE-14")
    trace_id_15 = generate_trace_id("TE-15")
    trace_id_33 = generate_trace_id("TE-33")
    
    assert trace_id_14 != trace_id_15, "Different keys should have different traces"
    assert trace_id_14 != trace_id_33, "Different keys should have different traces"
    assert trace_id_15 != trace_id_33, "Different keys should have different traces"
    print(f"✅ Different keys produce different TraceIDs")


def test_trace_id_format():
    """TraceID should be 32 hex characters (128 bits)."""
    trace_id = generate_trace_id("TE-14")
    
    assert len(trace_id) == 32, "TraceID should be 32 characters"
    assert all(c in "0123456789abcdef" for c in trace_id), "Should be hex"
    print(f"✅ TraceID format valid: 32 hex chars")


def test_span_id_unique():
    """SpanIDs should be unique each time."""
    span_id_1 = generate_span_id()
    span_id_2 = generate_span_id()
    span_id_3 = generate_span_id()
    
    assert span_id_1 != span_id_2, "SpanIDs should be unique"
    assert span_id_2 != span_id_3, "SpanIDs should be unique"
    print(f"✅ SpanIDs are unique: {span_id_1}, {span_id_2}, {span_id_3}")


def test_span_id_format():
    """SpanID should be 16 hex characters (64 bits)."""
    span_id = generate_span_id()
    
    assert len(span_id) == 16, "SpanID should be 16 characters"
    assert all(c in "0123456789abcdef" for c in span_id), "Should be hex"
    print(f"✅ SpanID format valid: 16 hex chars")


def test_extract_jira_key_from_jira():
    """Should extract Jira key from Jira webhook payload."""
    payload = {
        "webhookEvent": "jira:issue_created",
        "issue": {
            "key": "TE-42",
            "fields": {"summary": "Test issue"}
        }
    }
    
    jira_key = extract_jira_key(payload, "jira")
    assert jira_key == "TE-42", f"Expected TE-42, got {jira_key}"
    print(f"✅ Jira extraction: {jira_key}")


def test_extract_jira_key_from_gitlab_branch():
    """Should extract Jira key from GitLab branch name."""
    payload = {
        "object_kind": "push",
        "ref": "refs/heads/feature/TE-42-new-feature"
    }
    
    jira_key = extract_jira_key(payload, "gitlab")
    assert jira_key == "TE-42", f"Expected TE-42, got {jira_key}"
    print(f"✅ GitLab branch extraction: {jira_key}")


def test_extract_jira_key_from_gitlab_commit():
    """Should extract Jira key from GitLab commit message."""
    payload = {
        "object_kind": "push",
        "ref": "refs/heads/main",
        "commits": [
            {"message": "[TE-42] Fix critical bug"}
        ]
    }
    
    jira_key = extract_jira_key(payload, "gitlab")
    assert jira_key == "TE-42", f"Expected TE-42, got {jira_key}"
    print(f"✅ GitLab commit extraction: {jira_key}")


def test_extract_jira_key_from_gitlab_mr():
    """Should extract Jira key from GitLab MR title."""
    payload = {
        "object_kind": "merge_request",
        "object_attributes": {
            "title": "TE-42: Implement new feature",
            "source_branch": "feature/something",
            "target_branch": "main"
        }
    }
    
    jira_key = extract_jira_key(payload, "gitlab")
    assert jira_key == "TE-42", f"Expected TE-42, got {jira_key}"
    print(f"✅ GitLab MR title extraction: {jira_key}")


def test_extract_jira_key_from_gitlab_pipeline():
    """Should extract Jira key from GitLab pipeline with MR reference."""
    payload = {
        "object_kind": "pipeline",
        "object_attributes": {
            "id": 12345,
            "status": "success"
        },
        "merge_request": {
            "title": "TE-42: Pipeline test",
            "source_branch": "feature/TE-42-test"
        }
    }
    
    jira_key = extract_jira_key(payload, "gitlab")
    assert jira_key == "TE-42", f"Expected TE-42, got {jira_key}"
    print(f"✅ GitLab pipeline extraction: {jira_key}")


def test_extract_jira_key_from_gitlab_deployment():
    """Should extract Jira key from GitLab deployment commit title."""
    payload = {
        "object_kind": "deployment",
        "status": "success",
        "environment": "production",
        "commit_title": "TE-42: Deploy to production"
    }
    
    jira_key = extract_jira_key(payload, "gitlab")
    assert jira_key == "TE-42", f"Expected TE-42, got {jira_key}"
    print(f"✅ GitLab deployment extraction: {jira_key}")


def test_no_jira_key_returns_none():
    """Should return None when no Jira key is found."""
    payload = {
        "object_kind": "push",
        "ref": "refs/heads/main",
        "commits": [
            {"message": "Update README"}
        ]
    }
    
    jira_key = extract_jira_key(payload, "gitlab")
    assert jira_key is None, f"Expected None, got {jira_key}"
    print(f"✅ No Jira key returns None")


def test_jira_key_pattern():
    """Test the regex pattern for Jira keys."""
    valid_keys = ["TE-14", "PROJ-123", "ABC-1", "XY-99999"]
    invalid_keys = ["te-14", "TE14", "TE-", "-14", "123-456"]
    
    for key in valid_keys:
        match = JIRA_KEY_PATTERN.search(key)
        assert match, f"Should match: {key}"
    
    for key in invalid_keys:
        match = JIRA_KEY_PATTERN.search(key)
        assert not match, f"Should NOT match: {key}"
    
    print(f"✅ Jira key pattern works correctly")


def test_correlation_engine_class():
    """Test the CorrelationEngine class wrapper."""
    engine = CorrelationEngine()
    
    # Test methods exist and work
    trace_id = engine.generate_trace_id("TE-33")
    span_id = engine.generate_span_id()
    
    assert len(trace_id) == 32, "TraceID should be 32 chars"
    assert len(span_id) == 16, "SpanID should be 16 chars"
    
    # Test correlate() convenience method
    payload = {"issue": {"key": "TE-33"}}
    jira_key, corr_trace_id, corr_span_id = engine.correlate(payload, "jira")
    
    assert jira_key == "TE-33", "Should extract Jira key"
    assert corr_trace_id == trace_id, "Should use deterministic TraceID"
    
    print(f"✅ CorrelationEngine class works correctly")


def run_all_tests():
    """Run all tests and report results."""
    print("=" * 60)
    print("🧪 CORRELATION ENGINE TESTS")
    print("=" * 60)
    print()
    
    tests = [
        test_deterministic_trace_id,
        test_different_keys_different_traces,
        test_trace_id_format,
        test_span_id_unique,
        test_span_id_format,
        test_extract_jira_key_from_jira,
        test_extract_jira_key_from_gitlab_branch,
        test_extract_jira_key_from_gitlab_commit,
        test_extract_jira_key_from_gitlab_mr,
        test_extract_jira_key_from_gitlab_pipeline,
        test_extract_jira_key_from_gitlab_deployment,
        test_no_jira_key_returns_none,
        test_jira_key_pattern,
        test_correlation_engine_class,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            test()
            passed += 1
        except AssertionError as e:
            print(f"❌ {test.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"❌ {test.__name__}: Unexpected error: {e}")
            failed += 1
    
    print()
    print("=" * 60)
    print(f"📊 RESULTS: {passed} passed, {failed} failed")
    print("=" * 60)
    
    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
