"""
Telemetry Middleware - Main Application Entry Point

This FastAPI application receives webhook events from Jira and GitLab,
applies deterministic correlation (TraceID = MD5(JiraKey)), and exports
unified observability signals to Jaeger/Prometheus.

Author: Yvette Nuerkie Nartey
Thesis: Unified Workflow Observability in Platform Engineering
"""

from fastapi import FastAPI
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
    # TODO (TE-11): Initialize OpenTelemetry TracerProvider
    print("🚀 Telemetry Middleware starting up...")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    print("👋 Telemetry Middleware shutting down...")
