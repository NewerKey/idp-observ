"""
Tests for per-source webhook authentication.
Jira and GitLab are verified differently — see app/services/webhook_auth.py.
"""
import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


@pytest.mark.unit
class TestGitLabWebhookAuth:
    """GitLab: shared secret compared against the `X-Gitlab-Token` header."""

    def test_rejects_missing_token(self, monkeypatch):
        monkeypatch.setenv("GITLAB_WEBHOOK_SECRET", "expected-secret")
        response = client.post("/webhooks/gitlab", json={"object_kind": "push"})
        assert response.status_code == 401

    def test_rejects_wrong_token(self, monkeypatch):
        monkeypatch.setenv("GITLAB_WEBHOOK_SECRET", "expected-secret")
        response = client.post(
            "/webhooks/gitlab",
            json={"object_kind": "push"},
            headers={"X-Gitlab-Token": "wrong-secret"},
        )
        assert response.status_code == 401

    def test_accepts_correct_token(self, monkeypatch):
        monkeypatch.setenv("GITLAB_WEBHOOK_SECRET", "expected-secret")
        response = client.post(
            "/webhooks/gitlab",
            json={"object_kind": "push"},
            headers={"X-Gitlab-Token": "expected-secret"},
        )
        assert response.status_code == 200


@pytest.mark.unit
class TestJiraWebhookAuth:
    """Jira: no native signing, so a custom shared-secret header is required."""

    def test_rejects_missing_secret(self, monkeypatch):
        monkeypatch.setenv("JIRA_WEBHOOK_SECRET", "expected-secret")
        response = client.post("/webhooks/jira", json={"issue": {"key": "TEST-1"}})
        assert response.status_code == 401

    def test_rejects_wrong_secret(self, monkeypatch):
        monkeypatch.setenv("JIRA_WEBHOOK_SECRET", "expected-secret")
        response = client.post(
            "/webhooks/jira",
            json={"issue": {"key": "TEST-1"}},
            headers={"X-Webhook-Secret": "wrong-secret"},
        )
        assert response.status_code == 401

    def test_accepts_correct_secret(self, monkeypatch):
        monkeypatch.setenv("JIRA_WEBHOOK_SECRET", "expected-secret")
        response = client.post(
            "/webhooks/jira",
            json={"issue": {"key": "TEST-1"}},
            headers={"X-Webhook-Secret": "expected-secret"},
        )
        assert response.status_code == 200
