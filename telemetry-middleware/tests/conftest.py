"""
Pytest configuration and shared fixtures.
Provides reusable test data and setup for all tests.
"""
import pytest
import os
import sys
import importlib
from datetime import datetime, timezone
from pathlib import Path

# NEW IMPORTS: Required for resetting the singleton
from opentelemetry import trace
from app.telemetry import setup_telemetry, shutdown_telemetry

# Ensure app module is importable
sys.path.insert(0, str(Path(__file__).parent.parent))

# ============================================================================
# Telemetry Strategy Control (CRITICAL FIX)
# ============================================================================

def reset_otel_singleton():
    """
    Forces OpenTelemetry to forget its current global provider.
    Without this, switching strategies or restarting tests results in 
    invalid (0000...) Trace IDs.
    """
    importlib.reload(trace)

@pytest.fixture
def strategy_deterministic():
    """Fixture to force Deterministic correlation logic for a specific test."""
    reset_otel_singleton()
    os.environ["CORRELATION_STRATEGY"] = "deterministic"
    setup_telemetry(service_name="test-middleware-deterministic")
    yield
    shutdown_telemetry()

@pytest.fixture
def strategy_standard():
    """Fixture to force Standard (Random) correlation logic for a specific test."""
    reset_otel_singleton()
    os.environ["CORRELATION_STRATEGY"] = "standard"
    setup_telemetry(service_name="test-middleware-standard")
    yield
    shutdown_telemetry()

# ============================================================================
# Jira Fixtures (Kept exactly as provided)
# ============================================================================

@pytest.fixture
def sample_jira_payload():
    """Sample Jira issue created webhook payload."""
    return {
        "webhookEvent": "jira:issue_created",
        "timestamp": int(datetime.now(timezone.utc).timestamp() * 1000),
        "issue": {
            "key": "TEST-42",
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
            "key": "TEST-42",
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
# GitLab Fixtures (Kept exactly as provided)
# ============================================================================

@pytest.fixture
def sample_gitlab_push_payload():
    """Sample GitLab push webhook payload."""
    return {
        "object_kind": "push",
        "ref": "refs/heads/TEST-42-new-feature",
        "after": "abc123def456789",
        "commits": [
            {
                "message": "[TEST-42] Add new feature",
                "title": "[TEST-42] Add new feature",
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
            "ref": "refs/heads/TEST-42-new-feature",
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
        "commit_title": "[TEST-42] Deploy to production",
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
    Automatically reset both app state AND telemetry between tests.
    Ensures complete isolation.
    """
    from app.services.state_manager import get_state_manager
    
    # 1. Reset DORA Metrics
    state_mgr = get_state_manager()
    state_mgr.reset()

    # 2. Reset OpenTelemetry (Default to Deterministic if no specific fixture used)
    # This prevents the "Invalid ID" (0000...) error in general tests
    if "CORRELATION_STRATEGY" not in os.environ:
        os.environ["CORRELATION_STRATEGY"] = "deterministic"
    
    reset_otel_singleton()
    setup_telemetry(service_name="test-middleware-default")
    
    yield
    
    # Teardown
    shutdown_telemetry()
    state_mgr.reset()