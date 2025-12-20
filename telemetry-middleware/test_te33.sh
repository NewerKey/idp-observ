#!/bin/bash
# ============================================================
# TE-33 Full Stack Test - Deterministic Correlation
# ============================================================
# Tests that all events for the same Jira key share the same TraceID
#
# Usage:
#   ./test_te33.sh              # Uses default TE-9
#   ./test_te33.sh TE-42        # Uses TE-42
#   ./test_te33.sh PROJ-123     # Uses any Jira key
# ============================================================

set -e  # Exit on error

# Configuration
JIRA_KEY="${1:-TE-9}"
BASE_URL="${BASE_URL:-http://localhost:8000}"
JAEGER_URL="${JAEGER_URL:-http://localhost:16686}"

# Calculate expected TraceID (MD5 of Jira key)
EXPECTED_TRACE_ID=$(echo -n "$JIRA_KEY" | md5sum | cut -d' ' -f1)

# Branch name starts with Jira key (your convention)
BRANCH_NAME="$JIRA_KEY-test-branch"

# Project key (extract from Jira key, e.g., TE from TE-9)
PROJECT_KEY=$(echo "$JIRA_KEY" | cut -d'-' -f1)

echo ""
echo "============================================================"
echo "  TE-33: Full Stack Test - Deterministic Correlation"
echo "============================================================"
echo ""
echo "  Jira Key:          $JIRA_KEY"
echo "  Branch:            $BRANCH_NAME"
echo "  Expected TraceID:  $EXPECTED_TRACE_ID"
echo ""
echo "  Middleware:        $BASE_URL"
echo "  Jaeger:            $JAEGER_URL"
echo ""

# ------------------------------------------------------------
# Health Check
# ------------------------------------------------------------
echo "------------------------------------------------------------"
echo "Checking services..."
echo "------------------------------------------------------------"

if ! curl -s "$BASE_URL/health" > /dev/null 2>&1; then
    echo "[ERROR] Middleware not running at $BASE_URL"
    echo ""
    echo "Start with: docker-compose -f docker-compose.full.yml up --build"
    exit 1
fi
echo "[OK] Middleware is running"

if curl -s "$JAEGER_URL" > /dev/null 2>&1; then
    echo "[OK] Jaeger is running"
else
    echo "[WARN] Jaeger not accessible at $JAEGER_URL (traces may not be visible)"
fi
echo ""

# ------------------------------------------------------------
# Test 1: Deterministic Correlation
# ------------------------------------------------------------
echo "============================================================"
echo "Test 1: Verify Deterministic Correlation"
echo "============================================================"
echo "GET /webhooks/test-correlation/$JIRA_KEY"
echo ""

RESPONSE=$(curl -s "$BASE_URL/webhooks/test-correlation/$JIRA_KEY")
echo "$RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$RESPONSE"

# Extract trace_id from response
ACTUAL_TRACE_ID=$(echo "$RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)

echo ""
echo "Expected TraceID: $EXPECTED_TRACE_ID"
echo "Actual TraceID:   $ACTUAL_TRACE_ID"

if [ "$ACTUAL_TRACE_ID" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] TraceID is deterministic and matches MD5($JIRA_KEY)"
else
    echo ""
    echo "[ERROR] TraceID mismatch!"
    echo "The correlation engine may not be using MD5 correctly."
    exit 1
fi
echo ""

# ------------------------------------------------------------
# Test 2: Consistency (same key = same TraceID)
# ------------------------------------------------------------
echo "============================================================"
echo "Test 2: Verify Consistency (3 calls, same TraceID)"
echo "============================================================"

TRACE1=$(curl -s "$BASE_URL/webhooks/test-correlation/$JIRA_KEY" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
TRACE2=$(curl -s "$BASE_URL/webhooks/test-correlation/$JIRA_KEY" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
TRACE3=$(curl -s "$BASE_URL/webhooks/test-correlation/$JIRA_KEY" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)

echo "Call 1: $TRACE1"
echo "Call 2: $TRACE2"
echo "Call 3: $TRACE3"

if [ "$TRACE1" = "$TRACE2" ] && [ "$TRACE2" = "$TRACE3" ]; then
    echo ""
    echo "[OK] All 3 calls returned identical TraceID"
else
    echo ""
    echo "[ERROR] TraceIDs are inconsistent!"
    exit 1
fi
echo ""

# ------------------------------------------------------------
# Test 3: Uniqueness (different key = different TraceID)
# ------------------------------------------------------------
echo "============================================================"
echo "Test 3: Verify Uniqueness (different keys)"
echo "============================================================"

OTHER_KEY="${PROJECT_KEY}-999"
OTHER_TRACE=$(curl -s "$BASE_URL/webhooks/test-correlation/$OTHER_KEY" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)

echo "$JIRA_KEY:  $ACTUAL_TRACE_ID"
echo "$OTHER_KEY: $OTHER_TRACE"

if [ "$ACTUAL_TRACE_ID" != "$OTHER_TRACE" ]; then
    echo ""
    echo "[OK] Different Jira keys produce different TraceIDs"
else
    echo ""
    echo "[ERROR] Different keys should have different TraceIDs!"
    exit 1
fi
echo ""

# ------------------------------------------------------------
# Test 4: Jira Issue Created
# ------------------------------------------------------------
echo "============================================================"
echo "Test 4: Jira Webhook - Issue Created"
echo "============================================================"
echo "POST /webhooks/jira"
echo ""

JIRA_PAYLOAD=$(cat <<EOF
{
  "webhookEvent": "jira:issue_created",
  "timestamp": $(date +%s)000,
  "issue": {
    "key": "$JIRA_KEY",
    "id": "10042",
    "fields": {
      "summary": "Test issue for $JIRA_KEY",
      "status": {"name": "To Do"},
      "issuetype": {"name": "Story"},
      "project": {"key": "$PROJECT_KEY"},
      "created": "$(date -Iseconds)"
    }
  },
  "user": {"displayName": "Test User", "emailAddress": "test@example.com"}
}
EOF
)

JIRA_RESPONSE=$(curl -s -X POST "$BASE_URL/webhooks/jira" \
  -H "Content-Type: application/json" \
  -d "$JIRA_PAYLOAD")

echo "$JIRA_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$JIRA_RESPONSE"

JIRA_TRACE=$(echo "$JIRA_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
if [ "$JIRA_TRACE" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] Jira webhook correlated correctly"
else
    echo ""
    echo "[WARN] Jira TraceID mismatch: $JIRA_TRACE"
fi
echo ""
sleep 0.3

# ------------------------------------------------------------
# Test 5: GitLab Push
# ------------------------------------------------------------
echo "============================================================"
echo "Test 5: GitLab Webhook - Push Event"
echo "        Branch: $BRANCH_NAME"
echo "============================================================"
echo "POST /webhooks/gitlab"
echo ""

PUSH_PAYLOAD=$(cat <<EOF
{
  "object_kind": "push",
  "event_name": "push",
  "ref": "refs/heads/$BRANCH_NAME",
  "before": "0000000000000000000000000000000000000000",
  "after": "da1560886d4f094c3e6c9ef40349f7d38b5d27d7",
  "user_name": "Test User",
  "user_email": "test@example.com",
  "project": {
    "id": 1,
    "name": "Test Project",
    "web_url": "https://gitlab.example.com/test/project"
  },
  "commits": [
    {
      "id": "da1560886d4f094c3e6c9ef40349f7d38b5d27d7",
      "message": "$JIRA_KEY: Initial implementation",
      "timestamp": "$(date -Iseconds)",
      "author": {"name": "Test User", "email": "test@example.com"}
    }
  ],
  "total_commits_count": 1
}
EOF
)

PUSH_RESPONSE=$(curl -s -X POST "$BASE_URL/webhooks/gitlab" \
  -H "Content-Type: application/json" \
  -H "X-Gitlab-Event: Push Hook" \
  -d "$PUSH_PAYLOAD")

echo "$PUSH_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$PUSH_RESPONSE"

PUSH_TRACE=$(echo "$PUSH_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
PUSH_CORRELATED=$(echo "$PUSH_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('correlated', False))" 2>/dev/null)

if [ "$PUSH_TRACE" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] GitLab push correlated correctly (correlated: $PUSH_CORRELATED)"
else
    echo ""
    echo "[WARN] Push TraceID: $PUSH_TRACE (expected: $EXPECTED_TRACE_ID)"
fi
echo ""
sleep 0.3

# ------------------------------------------------------------
# Test 6: GitLab Merge Request
# ------------------------------------------------------------
echo "============================================================"
echo "Test 6: GitLab Webhook - Merge Request Merged"
echo "        $BRANCH_NAME -> main"
echo "============================================================"
echo "POST /webhooks/gitlab"
echo ""

MR_PAYLOAD=$(cat <<EOF
{
  "object_kind": "merge_request",
  "event_type": "merge_request",
  "user": {"name": "Test User", "email": "test@example.com"},
  "project": {
    "id": 1,
    "name": "Test Project",
    "web_url": "https://gitlab.example.com/test/project"
  },
  "object_attributes": {
    "iid": 42,
    "title": "$JIRA_KEY: Implement feature",
    "state": "merged",
    "action": "merge",
    "source_branch": "$BRANCH_NAME",
    "target_branch": "main",
    "created_at": "$(date -Iseconds)",
    "updated_at": "$(date -Iseconds)"
  }
}
EOF
)

MR_RESPONSE=$(curl -s -X POST "$BASE_URL/webhooks/gitlab" \
  -H "Content-Type: application/json" \
  -H "X-Gitlab-Event: Merge Request Hook" \
  -d "$MR_PAYLOAD")

echo "$MR_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$MR_RESPONSE"

MR_TRACE=$(echo "$MR_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
if [ "$MR_TRACE" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] GitLab MR correlated correctly"
else
    echo ""
    echo "[WARN] MR TraceID: $MR_TRACE (expected: $EXPECTED_TRACE_ID)"
fi
echo ""
sleep 0.3

# ------------------------------------------------------------
# Test 7: GitLab Pipeline
# ------------------------------------------------------------
echo "============================================================"
echo "Test 7: GitLab Webhook - Pipeline Success"
echo "============================================================"
echo "POST /webhooks/gitlab"
echo ""

PIPELINE_PAYLOAD=$(cat <<EOF
{
  "object_kind": "pipeline",
  "user": {"name": "Test User", "email": "test@example.com"},
  "project": {
    "id": 1,
    "name": "Test Project",
    "web_url": "https://gitlab.example.com/test/project"
  },
  "object_attributes": {
    "id": 12345,
    "iid": 100,
    "status": "success",
    "ref": "main",
    "source": "merge_request_event",
    "created_at": "$(date -Iseconds)",
    "finished_at": "$(date -Iseconds)"
  },
  "merge_request": {
    "iid": 42,
    "title": "$JIRA_KEY: Implement feature",
    "source_branch": "$BRANCH_NAME",
    "target_branch": "main"
  }
}
EOF
)

PIPELINE_RESPONSE=$(curl -s -X POST "$BASE_URL/webhooks/gitlab" \
  -H "Content-Type: application/json" \
  -H "X-Gitlab-Event: Pipeline Hook" \
  -d "$PIPELINE_PAYLOAD")

echo "$PIPELINE_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$PIPELINE_RESPONSE"

PIPELINE_TRACE=$(echo "$PIPELINE_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
if [ "$PIPELINE_TRACE" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] GitLab pipeline correlated correctly"
else
    echo ""
    echo "[WARN] Pipeline TraceID: $PIPELINE_TRACE (expected: $EXPECTED_TRACE_ID)"
fi
echo ""
sleep 0.3

# ------------------------------------------------------------
# Test 8: GitLab Deployment
# ------------------------------------------------------------
echo "============================================================"
echo "Test 8: GitLab Webhook - Deployment to Production"
echo "============================================================"
echo "POST /webhooks/gitlab"
echo ""

DEPLOY_PAYLOAD=$(cat <<EOF
{
  "object_kind": "deployment",
  "status": "success",
  "status_changed_at": "$(date -Iseconds)",
  "deployment_id": 42,
  "deployable_id": 100,
  "environment": "production",
  "environment_slug": "production",
  "project": {
    "id": 1,
    "name": "Test Project",
    "web_url": "https://gitlab.example.com/test/project"
  },
  "user": {"name": "Test User", "email": "test@example.com"},
  "short_sha": "da15608",
  "commit_title": "$JIRA_KEY: Deploy to production",
  "ref": "main"
}
EOF
)

DEPLOY_RESPONSE=$(curl -s -X POST "$BASE_URL/webhooks/gitlab" \
  -H "Content-Type: application/json" \
  -H "X-Gitlab-Event: Deployment Hook" \
  -d "$DEPLOY_PAYLOAD")

echo "$DEPLOY_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$DEPLOY_RESPONSE"

DEPLOY_TRACE=$(echo "$DEPLOY_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
if [ "$DEPLOY_TRACE" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] GitLab deployment correlated correctly"
else
    echo ""
    echo "[WARN] Deployment TraceID: $DEPLOY_TRACE (expected: $EXPECTED_TRACE_ID)"
fi
echo ""

# ------------------------------------------------------------
# Summary
# ------------------------------------------------------------
echo ""
echo "============================================================"
echo "                    TEST SUMMARY"
echo "============================================================"
echo ""
echo "  Jira Key:    $JIRA_KEY"
echo "  Branch:      $BRANCH_NAME"
echo "  TraceID:     $EXPECTED_TRACE_ID"
echo ""
echo "  Correlation Tests:"
echo "    [✓] Deterministic (MD5 of Jira key)"
echo "    [✓] Consistent (same key = same TraceID)"
echo "    [✓] Unique (different key = different TraceID)"
echo ""
echo "  Webhook Events Sent:"
echo "    1. jira.issue_created"
echo "    2. gitlab.push ($BRANCH_NAME)"
echo "    3. gitlab.merge_request (merged)"
echo "    4. gitlab.pipeline (success)"
echo "    5. gitlab.deployment (production)"
echo ""
echo "  All events should share TraceID: $EXPECTED_TRACE_ID"
echo ""
echo "============================================================"
echo "  View in Jaeger:"
echo "  $JAEGER_URL/trace/$EXPECTED_TRACE_ID"
echo "============================================================"
echo ""
echo "  Captured payloads: $BASE_URL/webhooks/payloads"
echo ""
echo "  Test with different keys:"
echo "    ./test_te33.sh TE-9"
echo "    ./test_te33.sh PROJ-123"
echo "    ./test_te33.sh ABC-456"
echo "============================================================"
