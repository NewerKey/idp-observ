"""
Smoke tests: Verify basic functionality and imports.
These tests should be fast and catch major breakage.
"""
import pytest

@pytest.mark.smoke
def test_python_version():
    """Verify Python version is 3.11+"""
    import sys
    assert sys.version_info >= (3, 11), "Python 3.11+ required"
    print(f"Python version: {sys.version}")

@pytest.mark.smoke
def test_correlation_engine_import():
    """Test that correlation engine can be imported."""
    from app.schemas.correlation_engine import (
        generate_trace_id,
        generate_span_id,
        extract_jira_key
    )
    
    assert callable(generate_trace_id)
    assert callable(generate_span_id)
    assert callable(extract_jira_key)
    print("Correlation engine imports successfully")

@pytest.mark.smoke
def test_basic_trace_id_generation():
    """Test basic Trace ID generation works."""
    from app.schemas.correlation_engine import generate_trace_id
    
    trace_id = generate_trace_id("TEST-1")
    
    assert trace_id is not None
    assert len(trace_id) == 32  # 128-bit hex
    assert all(c in "0123456789abcdef" for c in trace_id)
    print(f"Generated Trace ID: {trace_id}")

@pytest.mark.smoke
def test_state_manager_import():
    """Test that state manager can be imported."""
    from app.services.state_manager import get_state_manager
    
    state_mgr = get_state_manager()
    assert state_mgr is not None
    print("State manager imports successfully")

@pytest.mark.smoke
def test_mappers_import():
    """Test that mappers can be imported."""
    from app.schemas.mappers import (
        map_jira_event,
        map_gitlab_push_event,
        map_gitlab_deployment_event
    )
    
    assert callable(map_jira_event)
    assert callable(map_gitlab_push_event)
    assert callable(map_gitlab_deployment_event)
    print("Mappers import successfully")
