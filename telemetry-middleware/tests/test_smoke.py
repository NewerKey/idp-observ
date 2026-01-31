"""
Smoke Tests
Verifies that the application starts up and basic endpoints respond correctly.
"""
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health_check():
    """Verify /health/live returns 200 OK."""
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}

def test_readiness_check():
    """Verify /health/ready returns 200 OK."""
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}

def test_metrics_endpoint():
    """Verify Prometheus /metrics endpoint is exposed."""
    response = client.get("/metrics")
    assert response.status_code == 200
    # Check for some standard prometheus metric
    assert "process_cpu_seconds_total" in response.text

def test_debug_state_endpoint():
    """Verify the debug state endpoint is accessible."""
    response = client.get("/webhooks/debug/state")
    assert response.status_code == 200
    data = response.json()
    assert "active_workflows" in data
    assert "count" in data