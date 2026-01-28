"""
Unit tests for webhook payload mappers.
Tests conversion from raw webhooks to UnifiedEvent schema.
"""
import pytest
from datetime import datetime, timezone
from app.schemas.mappers import (
    map_jira_event,
    map_gitlab_push_event,
    map_gitlab_deployment_event,
    map_gitlab_pipeline_event
)
from app.schemas.unified_schema import EventType, EventSource


@pytest.mark.unit
class TestJiraMapper:
    """Test Jira webhook mapping."""
    
    def test_map_jira_issue_created(self, sample_jira_payload):
        """Test mapping Jira issue creation event."""
        event = map_jira_event(sample_jira_payload)
        
        assert event is not None
        assert event.event_type == EventType.ISSUE_CREATED
        assert event.source == EventSource.JIRA
        assert event.jira_key == "TEST-42"
        assert event.project == "TEST"
        assert event.status == "To Do"
        assert len(event.trace_id) == 32  # Valid Trace ID
        assert len(event.span_id) == 16   # Valid Span ID
        print(f"Jira issue created mapped: {event.jira_key}")
    
    def test_jira_deterministic_trace_id(self, sample_jira_payload):
        """Verify Trace ID is deterministic based on Jira key."""
        event1 = map_jira_event(sample_jira_payload)
        event2 = map_jira_event(sample_jira_payload)
        
        assert event1.trace_id == event2.trace_id
        print(f" Deterministic Trace ID: {event1.trace_id}")
    
    def test_jira_issue_transition(self, sample_jira_transition_payload):
        """Test mapping Jira issue transition event."""
        event = map_jira_event(sample_jira_transition_payload)
        
        assert event is not None
        assert event.event_type == EventType.ISSUE_TRANSITIONED
        assert event.jira_key == "TEST-42"
        assert event.status == "Done"
        assert event.previous_status == "In Progress"
        print(f"Jira transition mapped: {event.previous_status} → {event.status}")
    
    def test_jira_missing_key_returns_none(self):
        """Payload without Jira key should return None."""
        invalid_payload = {
            "webhookEvent": "jira:issue_created",
            "issue": {}  # Missing 'key'
        }
        
        event = map_jira_event(invalid_payload)
        assert event is None
        print("Invalid Jira payload → None")


@pytest.mark.unit
class TestGitLabPushMapper:
    """Test GitLab push webhook mapping."""
    
    def test_map_gitlab_push_with_jira_key(self, sample_gitlab_push_payload):
        """Test mapping GitLab push event."""
        event = map_gitlab_push_event(sample_gitlab_push_payload)
        
        assert event is not None
        assert event.event_type == EventType.COMMIT_PUSHED
        assert event.source == EventSource.GITLAB
        assert event.jira_key == "TEST-42"
        assert event.project == "test-project"
        assert event.ref == "refs/heads/feature/TEST-42-new-feature"
        assert event.commit_sha == "abc123def456789"
        print(f" GitLab push mapped: {event.jira_key}")
    
    def test_push_without_jira_key_returns_none(self):
        """Push to branch without Jira key should return None."""
        payload = {
            "object_kind": "push",
            "ref": "refs/heads/hotfix-urgent",
            "commits": [{"message": "Quick fix"}]
        }
        
        event = map_gitlab_push_event(payload)
        assert event is None
        print("Push without Jira key → None")
    
    def test_push_extracts_from_commit_message(self):
        """Extract Jira key from commit message."""
        payload = {
            "object_kind": "push",
            "ref": "refs/heads/main",
            "commits": [
                {"message": "[TEST-99] Important fix"}
            ]
        }
        
        event = map_gitlab_push_event(payload)
        assert event is not None
        assert event.jira_key == "TEST-99"
        print(f"Extracted from commit: {event.jira_key}")


@pytest.mark.unit
class TestGitLabPipelineMapper:
    """Test GitLab pipeline webhook mapping."""
    
    def test_map_gitlab_pipeline_success(self, sample_gitlab_pipeline_payload):
        """Test mapping successful pipeline."""
        event = map_gitlab_pipeline_event(sample_gitlab_pipeline_payload)
        
        assert event is not None
        assert event.event_type == EventType.PIPELINE_COMPLETED
        assert event.jira_key == "TEST-42"
        assert event.status == "success"
        assert event.pipeline_id == "12345"
        print(f"Pipeline mapped: {event.status}")
    
    def test_pipeline_without_jira_key_returns_none(self):
        """Pipeline without Jira key should return None."""
        payload = {
            "object_kind": "pipeline",
            "object_attributes": {
                "ref": "main",  # No Jira key
                "status": "success"
            }
        }
        
        event = map_gitlab_pipeline_event(payload)
        assert event is None
        print("Pipeline without Jira key → None")


@pytest.mark.unit
class TestGitLabDeploymentMapper:
    """Test GitLab deployment webhook mapping."""
    
    def test_map_successful_deployment(self, sample_gitlab_deployment_payload):
        """Test mapping successful deployment."""
        event = map_gitlab_deployment_event(sample_gitlab_deployment_payload)
        
        assert event is not None
        assert event.event_type == EventType.DEPLOYMENT_COMPLETED
        assert event.source == EventSource.GITLAB
        assert event.jira_key == "TEST-42"
        assert event.status == "success"
        assert event.environment == "production"
        print(f"Deployment mapped: {event.status} to {event.environment}")
    
    def test_deployment_without_jira_key_returns_none(self):
        """Deployment without Jira key should return None."""
        payload = {
            "object_kind": "deployment",
            "status": "success",
            "commit_title": "Deploy hotfix"  # No Jira key
        }
        
        event = map_gitlab_deployment_event(payload)
        assert event is None
        print("Deployment without Jira key → None")
    
    def test_deployment_status_mapping(self):
        """Test different deployment statuses map correctly."""
        base_payload = {
            "object_kind": "deployment",
            "commit_title": "[TEST-42] Deploy",
            "status_changed_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S +0000")
        }
        
        # Test success
        success_payload = {**base_payload, "status": "success"}
        event = map_gitlab_deployment_event(success_payload)
        assert event.event_type == EventType.DEPLOYMENT_COMPLETED
        assert event.status == "success"
        
        # Test running
        running_payload = {**base_payload, "status": "running"}
        event = map_gitlab_deployment_event(running_payload)
        assert event.event_type == EventType.DEPLOYMENT_STARTED
        
        print("Deployment status mapping correct")
