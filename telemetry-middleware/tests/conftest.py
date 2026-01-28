"""
Pytest configuration and shared fixtures.
Provides reusable test data and setup for all tests.
"""
import pytest
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# Ensure app module is importable
sys.path.insert(0, str(Path(__file__).parent.parent))

# Set test environment variables
os.environ["CORRELATION_STRATEGY"] = "deterministic"
os.environ["OTEL_SERVICE_NAME"] = "test-middleware"

# ============================================================================
# Jira Fixtures
# ============================================================================

@pytest.fixture
def sample_jira_payload():
    """Sample Jira issue created webhook payload."""
    return {
        "webhookEvent": "jira:issue_created",
        "timestamp": int(datetime.now(timezone.utc).timestamp() * 1000),
        "issue": {
            "key": "TEST-123",
            "fields": {
                "summary": "Test issue for validation",
                "status": {"name": "To Do"},
                "project": {"key": "TEST"}
            }
        },
        "user": {
            "displayName": "Test User"
        }
    }

@pytest.fixture
def sample_jira_transition_payload():
    """Sample Jira issue transition webhook payload."""
    return {
        "webhookEvent": "jira:issue_updated",
        "timestamp": int(datetime.now(timezone.utc).timestamp() * 1000),
        "issue": {
            "key": "TEST-123",
            "fields": {
                "summary": "Test issue",
                "status": {"name": "Done"},
                "project": {"key": "TEST"}
            }
        },
        "changelog": {
            "items": [
                {
                    "fieldId": "status",
                    "fromString": "In Progress",
                    "toString": "Done"
                }
            ]
        },
        "user": {
            "displayName": "Test User"
        }
    }

# ============================================================================
# GitLab Fixtures
# ============================================================================

@pytest.fixture
def sample_gitlab_push_payload():
    """Sample GitLab push webhook payload."""
    return {
        "object_kind": "push",
        "ref": "refs/heads/TEST-123-new-feature",
        "after": "abc123def456789",
        "commits": [
            {
                "message": "[TEST-123] Add new feature",
                "title": "[TEST-123] Add new feature",
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
        ],
        "project": {
            "name": "test-project",
            "path_with_namespace": "user/test-project"
        },
        "user_username": "testuser",
        "user_name": "Test User"
    }

@pytest.fixture
def sample_gitlab_pipeline_payload():
    """Sample GitLab pipeline webhook payload."""
    return {
        "object_kind": "pipeline",
        "object_attributes": {
            "id": 12345,
            "ref": "TEST-123-new-feature",
            "sha": "abc123def456789",
            "status": "success",
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        },
        "project": {
            "name": "test-project"
        },
        "user": {
            "username": "testuser",
            "name": "Test User"
        }
    }

@pytest.fixture
def sample_gitlab_deployment_payload():
    """Sample GitLab deployment webhook payload."""
    return {
        "object_kind": "deployment",
        "status": "success",
        "environment": "production",
        "commit_title": "[TEST-123] Deploy to production",
        "commit_url": "https://gitlab.com/user/repo/-/commit/abc123",
        "status_changed_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S +0000"),
        "project": {
            "name": "test-project",
            "path_with_namespace": "user/test-project"
        },
        "user": {
            "name": "Test User",
            "username": "testuser"
        }
    }

# ============================================================================
# Cleanup Fixtures
# ============================================================================

@pytest.fixture(autouse=True)
def reset_state_between_tests():
    """
    Automatically reset state manager between tests.
    This ensures test isolation.
    """
    from app.services.state_manager import get_state_manager
    
    # Setup: reset state before test
    state_mgr = get_state_manager()
    state_mgr.reset()
    
    yield  # Test runs here
    
    # Teardown: reset state after test
    state_mgr.reset()
