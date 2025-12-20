#!/bin/bash
# ============================================================
# TE-33 Full Stack Test - Dynamic Jira Key Support
# ============================================================
# Tests deterministic correlation with ANY Jira key
#
# Usage:
#   ./test_te33.sh              # Uses default TE-9
#   ./test_te33.sh TE-42        # Uses TE-42
#   ./test_te33.sh PROJ-123     # Uses PROJ-123
# ============================================================

# Get Jira key from argument or use default
JIRA_KEY="${1:-TE-9}"

BASE_URL="${BASE_URL:-http://localhost:8000}"
JAEGER_URL="${JAEGER_URL:-http://localhost:16686}"

# Calculate expected TraceID (MD5 of Jira key)
EXPECTED_TRACE_ID=$(echo -n "$JIRA_KEY" | md5sum | cut -d' ' -f1)

echo ""
echo "============================================================"
echo "  TE-33: Full Stack Test - Deterministic Correlation"
echo "============================================================"
echo ""
echo "Jira Key:     $JIRA_KEY"
echo "Expected TraceID: $EXPECTED_TRACE_ID"
echo ""
echo "Middleware: $BASE_URL"
echo "Jaeger:     $JAEGER_URL"
echo ""

# ------------------------------------------------------------
# Step 0: Health Check
# ------------------------------------------------------------
echo "Checking services..."

if ! curl -s "$BASE_URL/health" > /dev/null 2>&1; then
    echo "[ERROR] Middleware not running at $BASE_URL"
    echo "Run: docker-compose -f docker-compose.full.yml up --build"
    exit 1
fi
echo "[OK] Middleware is running"

if ! curl -s "$JAEGER_URL" > /dev/null 2>&1; then
    echo "[WARN] Jaeger not accessible at $JAEGER_URL"
else
    echo "[OK] Jaeger is running"
fi
echo ""

# ------------------------------------------------------------
# Step 1: Test Correlation Endpoint
# ------------------------------------------------------------
echo "============================================================"
echo "Step 1: Verify Deterministic Correlation for $JIRA_KEY"
echo "============================================================"

RESPONSE=$(curl -s "$BASE_URL/webhook/test-correlation/$JIRA_KEY")
echo "$RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$RESPONSE"

# Extract trace_id from response
ACTUAL_TRACE_ID=$(echo "$RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)

echo ""
echo "Expected: $EXPECTED_TRACE_ID"
echo "Actual:   $ACTUAL_TRACE_ID"

if [ "$ACTUAL_TRACE_ID" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] TraceID is deterministic and correct!"
else
    echo ""
    echo "[ERROR] TraceID mismatch!"
    exit 1
fi
echo ""

# ------------------------------------------------------------
# Step 2: Test with same key multiple times (should be same TraceID)
# ------------------------------------------------------------
echo "============================================================"
echo "Step 2: Verify Consistency (3 calls, same TraceID)"
echo "============================================================"

TRACE1=$(curl -s "$BASE_URL/webhook/test-correlation/$JIRA_KEY" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
TRACE2=$(curl -s "$BASE_URL/webhook/test-correlation/$JIRA_KEY" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
TRACE3=$(curl -s "$BASE_URL/webhook/test-correlation/$JIRA_KEY" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)

echo "Call 1: $TRACE1"
echo "Call 2: $TRACE2"
echo "Call 3: $TRACE3"

if [ "$TRACE1" = "$TRACE2" ] && [ "$TRACE2" = "$TRACE3" ]; then
    echo ""
    echo "[OK] All 3 calls returned the same TraceID"
else
    echo ""
    echo "[ERROR] TraceIDs are not consistent!"
    exit 1
fi
echo ""

# ------------------------------------------------------------
# Step 3: Test with different key (should be different TraceID)
# ------------------------------------------------------------
echo "============================================================"
echo "Step 3: Verify Different Keys = Different TraceIDs"
echo "============================================================"

# Generate a different key
OTHER_KEY="${JIRA_KEY}-OTHER"
OTHER_TRACE=$(curl -s "$BASE_URL/webhook/test-correlation/$OTHER_KEY" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)

echo "$JIRA_KEY TraceID:    $ACTUAL_TRACE_ID"
echo "$OTHER_KEY TraceID: $OTHER_TRACE"

if [ "$ACTUAL_TRACE_ID" != "$OTHER_TRACE" ]; then
    echo ""
    echo "[OK] Different keys produce different TraceIDs"
else
    echo ""
    echo "[ERROR] Different keys should have different TraceIDs!"
    exit 1
fi
echo ""

# ------------------------------------------------------------
# Step 4: Jira Webhook with dynamic key
# ------------------------------------------------------------
echo "============================================================"
echo "Step 4: Jira Issue Created ($JIRA_KEY)"
echo "============================================================"

JIRA_RESPONSE=$(curl -s -X POST "$BASE_URL/webhook/jira" \
  -H "Content-Type: application/json" \
  -d "{
    \"webhookEvent\": \"jira:issue_created\",
    \"timestamp\": $(date +%s)000,
    \"issue\": {
      \"key\": \"$JIRA_KEY\",
      \"id\": \"10042\",
      \"fields\": {
        \"summary\": \"Test issue for $JIRA_KEY\",
        \"status\": {\"name\": \"To Do\"},
        \"issuetype\": {\"name\": \"Story\"},
        \"project\": {\"key\": \"$(echo $JIRA_KEY | cut -d'-' -f1)\"}
      }
    },
    \"user\": {\"displayName\": \"Test User\"}
  }")

echo "$JIRA_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$JIRA_RESPONSE"

# Verify TraceID in response
JIRA_TRACE=$(echo "$JIRA_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
if [ "$JIRA_TRACE" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] Jira webhook returned correct TraceID"
else
    echo ""
    echo "[WARN] Jira TraceID: $JIRA_TRACE (expected: $EXPECTED_TRACE_ID)"
fi
echo ""
sleep 0.5

# ------------------------------------------------------------
# Step 5: GitLab Push with dynamic key
# ------------------------------------------------------------
echo "============================================================"
echo "Step 5: GitLab Push (feature/$JIRA_KEY-test-branch)"
echo "============================================================"

GITLAB_PUSH_RESPONSE=$(curl -s -X POST "$BASE_URL/webhook/gitlab" \
  -H "Content-Type: application/json" \
  -H "X-Gitlab-Event: Push Hook" \
  -d "{
    \"object_kind\": \"push\",
    \"ref\": \"refs/heads/feature/$JIRA_KEY-test-branch\",
    \"before\": \"0000000000000000000000000000000000000000\",
    \"after\": \"da1560886d4f094c3e6c9ef40349f7d38b5d27d7\",
    \"user_name\": \"Test User\",
    \"project\": {\"id\": 1, \"name\": \"Test Project\"},
    \"commits\": [
      {\"message\": \"[$JIRA_KEY] Initial commit\"}
    ]
  }")

echo "$GITLAB_PUSH_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$GITLAB_PUSH_RESPONSE"

PUSH_TRACE=$(echo "$GITLAB_PUSH_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
if [ "$PUSH_TRACE" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] GitLab push returned correct TraceID"
else
    echo ""
    echo "[WARN] Push TraceID: $PUSH_TRACE (expected: $EXPECTED_TRACE_ID)"
fi
echo ""
sleep 0.5

# ------------------------------------------------------------
# Step 6: GitLab Merge Request with dynamic key
# ------------------------------------------------------------
echo "============================================================"
echo "Step 6: GitLab Merge Request Merged ($JIRA_KEY)"
echo "============================================================"

GITLAB_MR_RESPONSE=$(curl -s -X POST "$BASE_URL/webhook/gitlab" \
  -H "Content-Type: application/json" \
  -H "X-Gitlab-Event: Merge Request Hook" \
  -d "{
    \"object_kind\": \"merge_request\",
    \"event_type\": \"merge_request\",
    \"project\": {\"id\": 1, \"name\": \"Test Project\"},
    \"user\": {\"name\": \"Test User\"},
    \"object_attributes\": {
      \"iid\": 42,
      \"title\": \"$JIRA_KEY: Test merge request\",
      \"state\": \"merged\",
      \"action\": \"merge\",
      \"source_branch\": \"feature/$JIRA_KEY-test-branch\",
      \"target_branch\": \"main\"
    }
  }")

echo "$GITLAB_MR_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$GITLAB_MR_RESPONSE"

MR_TRACE=$(echo "$GITLAB_MR_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
if [ "$MR_TRACE" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] GitLab MR returned correct TraceID"
else
    echo ""
    echo "[WARN] MR TraceID: $MR_TRACE (expected: $EXPECTED_TRACE_ID)"
fi
echo ""
sleep 0.5

# ------------------------------------------------------------
# Step 7: GitLab Pipeline with dynamic key
# ------------------------------------------------------------
echo "============================================================"
echo "Step 7: GitLab Pipeline Success"
echo "============================================================"

GITLAB_PIPELINE_RESPONSE=$(curl -s -X POST "$BASE_URL/webhook/gitlab" \
  -H "Content-Type: application/json" \
  -H "X-Gitlab-Event: Pipeline Hook" \
  -d "{
    \"object_kind\": \"pipeline\",
    \"project\": {\"id\": 1, \"name\": \"Test Project\"},
    \"user\": {\"name\": \"Test User\"},
    \"object_attributes\": {
      \"id\": 12345,
      \"status\": \"success\",
      \"ref\": \"main\",
      \"source\": \"merge_request_event\"
    },
    \"merge_request\": {
      \"iid\": 42,
      \"title\": \"$JIRA_KEY: Test merge request\",
      \"source_branch\": \"feature/$JIRA_KEY-test-branch\"
    }
  }")

echo "$GITLAB_PIPELINE_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$GITLAB_PIPELINE_RESPONSE"

PIPELINE_TRACE=$(echo "$GITLAB_PIPELINE_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
if [ "$PIPELINE_TRACE" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] GitLab pipeline returned correct TraceID"
else
    echo ""
    echo "[WARN] Pipeline TraceID: $PIPELINE_TRACE (expected: $EXPECTED_TRACE_ID)"
fi
echo ""
sleep 0.5

# ------------------------------------------------------------
# Step 8: GitLab Deployment with dynamic key
# ------------------------------------------------------------
echo "============================================================"
echo "Step 8: GitLab Deployment to Production"
echo "============================================================"

GITLAB_DEPLOY_RESPONSE=$(curl -s -X POST "$BASE_URL/webhook/gitlab" \
  -H "Content-Type: application/json" \
  -H "X-Gitlab-Event: Deployment Hook" \
  -d "{
    \"object_kind\": \"deployment\",
    \"status\": \"success\",
    \"deployment_id\": 42,
    \"environment\": \"production\",
    \"project\": {\"id\": 1, \"name\": \"Test Project\"},
    \"user\": {\"name\": \"Test User\"},
    \"commit_title\": \"$JIRA_KEY: Deploy to production\"
  }")

echo "$GITLAB_DEPLOY_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$GITLAB_DEPLOY_RESPONSE"

DEPLOY_TRACE=$(echo "$GITLAB_DEPLOY_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('trace_id', ''))" 2>/dev/null)
if [ "$DEPLOY_TRACE" = "$EXPECTED_TRACE_ID" ]; then
    echo ""
    echo "[OK] GitLab deployment returned correct TraceID"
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
echo "TEST SUMMARY"
echo "============================================================"
echo ""
echo "Jira Key:  $JIRA_KEY"
echo "TraceID:   $EXPECTED_TRACE_ID"
echo ""
echo "Events sent:"
echo "  1. jira.issue_created"
echo "  2. gitlab.push"
echo "  3. gitlab.merge_request"
echo "  4. gitlab.pipeline"
echo "  5. gitlab.deployment"
echo ""
echo "All events should share the same TraceID!"
echo ""
echo "View trace in Jaeger:"
echo "  $JAEGER_URL/trace/$EXPECTED_TRACE_ID"
echo ""
echo "============================================================"
echo "To test with a different Jira key:"
echo "  ./test_te33.sh PROJ-123"
echo "  ./test_te33.sh ABC-456"
echo "============================================================"
