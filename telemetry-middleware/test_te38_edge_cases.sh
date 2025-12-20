#!/bin/bash
# ============================================================
# TE-38 Edge Case Tests - Error Handling Validation
# ============================================================
# Tests that the middleware handles invalid inputs gracefully
# and returns appropriate HTTP status codes.
#
# Usage:
#   ./test_te38_edge_cases.sh
#   BASE_URL=https://abc.ngrok.app ./test_te38_edge_cases.sh
# ============================================================

set -e

BASE_URL="${BASE_URL:-http://localhost:8000}"
PASS_COUNT=0
FAIL_COUNT=0

echo ""
echo "============================================================"
echo "  TE-38: Edge Case Tests - Error Handling"
echo "============================================================"
echo ""
echo "  Middleware: $BASE_URL"
echo ""

# Helper function to test an endpoint
test_endpoint() {
    local name="$1"
    local method="$2"
    local endpoint="$3"
    local data="$4"
    local expected_status="$5"
    local content_type="${6:-application/json}"
    
    echo "------------------------------------------------------------"
    echo "Test: $name"
    echo "$method $endpoint"
    echo "Expected: HTTP $expected_status"
    echo ""
    
    if [ "$method" = "POST" ]; then
        response=$(curl -s -w "\n%{http_code}" -X POST "$BASE_URL$endpoint" \
            -H "Content-Type: $content_type" \
            -d "$data" 2>/dev/null)
    else
        response=$(curl -s -w "\n%{http_code}" "$BASE_URL$endpoint" 2>/dev/null)
    fi
    
    # Extract status code (last line)
    status_code=$(echo "$response" | tail -n1)
    body=$(echo "$response" | sed '$d')
    
    echo "Response: HTTP $status_code"
    echo "$body" | python3 -m json.tool 2>/dev/null | head -10 || echo "$body" | head -5
    echo ""
    
    if [ "$status_code" = "$expected_status" ]; then
        echo "[PASS] ✅ Got expected status $expected_status"
        PASS_COUNT=$((PASS_COUNT + 1))
    else
        echo "[FAIL] ❌ Expected $expected_status, got $status_code"
        FAIL_COUNT=$((FAIL_COUNT + 1))
    fi
    echo ""
}

# ------------------------------------------------------------
# Health Check
# ------------------------------------------------------------
echo "Checking middleware is running..."
if ! curl -s "$BASE_URL/health" > /dev/null 2>&1; then
    echo "[ERROR] Middleware not running at $BASE_URL"
    echo "Start with: docker-compose -f docker-compose.full.yml up --build"
    exit 1
fi
echo "[OK] Middleware is running"
echo ""

# ============================================================
# Test 1: Invalid JSON
# ============================================================
test_endpoint \
    "Invalid JSON - Jira" \
    "POST" \
    "/webhooks/jira" \
    "this is not json" \
    "400"

# ============================================================
# Test 2: Empty Payload
# ============================================================
test_endpoint \
    "Empty JSON object - Jira" \
    "POST" \
    "/webhooks/jira" \
    "{}" \
    "400"

# ============================================================
# Test 3: Missing issue field (Jira)
# ============================================================
test_endpoint \
    "Missing 'issue' field - Jira" \
    "POST" \
    "/webhooks/jira" \
    '{"webhookEvent": "jira:issue_created", "user": {"name": "test"}}' \
    "400"

# ============================================================
# Test 4: Missing issue.key (Jira)
# ============================================================
test_endpoint \
    "Missing 'issue.key' field - Jira" \
    "POST" \
    "/webhooks/jira" \
    '{"webhookEvent": "jira:issue_created", "issue": {"id": "123", "fields": {}}}' \
    "400"

# ============================================================
# Test 5: Invalid JSON - GitLab
# ============================================================
test_endpoint \
    "Invalid JSON - GitLab" \
    "POST" \
    "/webhooks/gitlab" \
    "{not valid json" \
    "400"

# ============================================================
# Test 6: Empty payload - GitLab
# ============================================================
test_endpoint \
    "Empty JSON object - GitLab" \
    "POST" \
    "/webhooks/gitlab" \
    "{}" \
    "400"

# ============================================================
# Test 7: Missing object_kind - GitLab
# ============================================================
test_endpoint \
    "Missing 'object_kind' - GitLab" \
    "POST" \
    "/webhooks/gitlab" \
    '{"project": {"id": 1}, "ref": "main"}' \
    "400"

# ============================================================
# Test 8: Valid Jira webhook (should succeed)
# ============================================================
test_endpoint \
    "Valid Jira webhook" \
    "POST" \
    "/webhooks/jira" \
    '{"webhookEvent": "jira:issue_created", "issue": {"key": "TE-38", "fields": {"summary": "Test"}}}' \
    "200"

# ============================================================
# Test 9: Valid GitLab webhook (should succeed)
# ============================================================
test_endpoint \
    "Valid GitLab push webhook" \
    "POST" \
    "/webhooks/gitlab" \
    '{"object_kind": "push", "ref": "refs/heads/TE-38-test", "commits": []}' \
    "200"

# ============================================================
# Test 10: GitLab without Jira key (should still succeed)
# ============================================================
test_endpoint \
    "GitLab push without Jira key (uncorrelated)" \
    "POST" \
    "/webhooks/gitlab" \
    '{"object_kind": "push", "ref": "refs/heads/feature-no-jira-key", "commits": []}' \
    "200"

# ============================================================
# Test 11: Debug endpoint with invalid JSON (should still work)
# ============================================================
test_endpoint \
    "Debug endpoint with invalid JSON" \
    "POST" \
    "/webhooks/debug" \
    "not json at all" \
    "200"

# ============================================================
# Test 12: Test correlation with valid key
# ============================================================
test_endpoint \
    "Test correlation endpoint" \
    "GET" \
    "/webhooks/test-correlation/TE-38" \
    "" \
    "200"

# ============================================================
# Test 13: Payload file not found
# ============================================================
test_endpoint \
    "Get non-existent payload file" \
    "GET" \
    "/webhooks/payloads/nonexistent_file.json" \
    "" \
    "404"

# ============================================================
# Test 14: Path traversal attempt (security)
# ============================================================
test_endpoint \
    "Path traversal attempt (should be blocked)" \
    "GET" \
    "/webhooks/payloads/../../../etc/passwd" \
    "" \
    "400"

# ============================================================
# Summary
# ============================================================
echo ""
echo "============================================================"
echo "                    TEST SUMMARY"
echo "============================================================"
echo ""
echo "  Passed: $PASS_COUNT"
echo "  Failed: $FAIL_COUNT"
echo "  Total:  $((PASS_COUNT + FAIL_COUNT))"
echo ""

if [ $FAIL_COUNT -eq 0 ]; then
    echo "  ✅ All tests passed!"
    echo ""
    echo "  TE-38 Acceptance Criteria:"
    echo "    [✓] Invalid JSON returns 400"
    echo "    [✓] Missing required fields return 400"
    echo "    [✓] Valid webhooks return 200"
    echo "    [✓] Errors are handled gracefully (no crashes)"
    echo "    [✓] Security checks in place"
else
    echo "  ❌ Some tests failed. Check the output above."
fi
echo ""
echo "============================================================"
echo "  Next: Run happy path test"
echo "  ./test_te33.sh TE-38"
echo "============================================================"
