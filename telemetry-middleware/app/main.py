"""
Telemetry Middleware - Main Application Entry Point

This FastAPI application receives webhook events from Jira and GitLab,
applies deterministic correlation (TraceID = MD5(JiraKey)), and exports
unified observability signals to Jaeger/Prometheus.

Author: Yvette Nuerkie Nartey
Thesis: Unified Workflow Observability in Platform Engineering
"""

from fastapi import FastAPI
from fastapi.responses import RedirectResponse, PlainTextResponse
from app.routers import health, webhooks

#FastAPI application
app = FastAPI(
    title="Telemetry Middleware",
    description="Webhook receiver for Jira/GitLab events with deterministic trace correlation",
    version="0.1.0",
)

#routers
app.include_router(health.router, tags=["Health"])
app.include_router(webhooks.router, prefix="/webhooks", tags=["Webhooks"])


@app.on_event("startup")
async def startup_event():
    """Initialize OpenTelemetry instrumentation on startup."""
    # TODO: Initialize OpenTelemetry TracerProvider
    print("🚀 Telemetry Middleware starting up...")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    print("👋 Telemetry Middleware shutting down...")

@app.get("/", include_in_schema=False)
async def root():
    """Redirect root to API docs."""
    return RedirectResponse(url="/docs")


@app.get("/metrics", include_in_schema=False)
async def metrics():
    """
    Prometheus metrics endpoint (stub).
    
    Will be replaced with real metrics in TE-12.
    For now, returns empty metrics to silence Prometheus 404s.
    """
    # Basic Prometheus format - will add real metrics later
    metrics_output = """# HELP telemetry_middleware_up Middleware is running
# TYPE telemetry_middleware_up gauge
telemetry_middleware_up 1

# HELP telemetry_middleware_webhooks_received_total Total webhooks received
# TYPE telemetry_middleware_webhooks_received_total counter
telemetry_middleware_webhooks_received_total{source="jira"} 0
telemetry_middleware_webhooks_received_total{source="gitlab"} 0
"""
    return PlainTextResponse(metrics_output, media_type="text/plain")
