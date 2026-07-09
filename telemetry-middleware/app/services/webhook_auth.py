"""
Webhook Authentication

Jira and GitLab don't authenticate inbound webhooks the same way, so each
source gets its own verifier rather than one generic "HMAC signature" check:

- GitLab sends a static secret in the `X-Gitlab-Token` header — a shared-secret
  string compare, not a cryptographic signature over the payload.
- Jira Cloud's built-in webhook feature has no signing mechanism at all. The
  workaround: a shared secret delivered via a custom header, added manually
  through a Jira Automation "Send web request" action (or equivalent).
"""
import hmac
import logging
import os

from fastapi import Request

logger = logging.getLogger(__name__)

JIRA_SECRET_HEADER = "X-Webhook-Secret"


def verify_gitlab_token(request: Request) -> bool:
    """Compare GitLab's `X-Gitlab-Token` header against the configured secret."""
    expected = os.getenv("GITLAB_WEBHOOK_SECRET", "gitlab_webhook_secret_change_me")
    received = request.headers.get("X-Gitlab-Token", "")
    return hmac.compare_digest(received, expected)


def verify_jira_secret(request: Request) -> bool:
    """
    Compare a caller-supplied shared secret against the configured value.
    Jira has no native webhook signing, so this header must be added manually
    via a Jira Automation rule (or equivalent) that calls this endpoint.
    """
    expected = os.getenv("JIRA_WEBHOOK_SECRET", "jira_webhook_secret_change_me")
    received = request.headers.get(JIRA_SECRET_HEADER, "")
    return hmac.compare_digest(received, expected)
