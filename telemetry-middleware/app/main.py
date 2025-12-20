"""
Telemetry Middleware - Main Application Entry Point

This FastAPI application receives webhook events from Jira and GitLab,
applies deterministic correlation (TraceID = MD5(JiraKey)), and exports
unified observability signals to Jaeger/Prometheus.

Author: Yvette Nuerkie Nartey
Thesis: Unified Workflow Observability in Platform Engineering
"""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from opentelemetry import trace
from app.telemetry import setup_telemetry, shutdown_telemetry

from fastapi.responses import RedirectResponse, PlainTextResponse
from app.routers import health, webhooks


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configuration from environment variables
SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "telemetry-middleware")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "0.1.0")
OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager.
    
    Handles startup and shutdown events:
    - Startup: Initialize OpenTelemetry
    - Shutdown: Flush pending spans
    """
    # === STARTUP ===
    logger.info("🚀 Starting Telemetry Middleware...")
    
    # Initialize OpenTelemetry
    tracer = setup_telemetry(
        service_name=SERVICE_NAME,
        service_version=SERVICE_VERSION,
        otlp_endpoint=OTLP_ENDPOINT,
    )
    
    # Store tracer in app state for access in routes
    app.state.tracer = tracer
    
    # Create a test span to verify Jaeger connection
    with tracer.start_as_current_span("startup.test") as span:
        span.set_attribute("test.message", "Telemetry Middleware started successfully")
        span.set_attribute("service.name", SERVICE_NAME)
        logger.info("📍 Created startup test span")
    
    logger.info(f"✅ Telemetry Middleware ready | Service: {SERVICE_NAME}")
    
    yield  # Application runs here
    
    # === SHUTDOWN ===
    logger.info("🛑 Shutting down Telemetry Middleware...")
    shutdown_telemetry()
    logger.info("👋 Goodbye!")


#FastAPI application
app = FastAPI(
    title="Telemetry Middleware",
    description="Webhook receiver with deterministic trace correlation for unified observability",
    version=SERVICE_VERSION,
    lifespan=lifespan
)

#routers
app.include_router(health.router, tags=["Health"])
app.include_router(webhooks.router, prefix="/webhooks", tags=["Webhooks"])


@app.get("/")
async def root():
    """Root endpoint with service information."""
    return {
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "status": "running",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/test-span")
async def create_test_span():
    """
    Create a test span to verify Jaeger integration.
    
    Use this endpoint to confirm spans appear in Jaeger UI.
    """
    tracer = trace.get_tracer(SERVICE_NAME)
    
    with tracer.start_as_current_span("test.manual_span") as span:
        span.set_attribute("test.endpoint", "/test-span")
        span.set_attribute("test.purpose", "Verify Jaeger integration")
        span.set_attribute("workflow.demo", True)
        
        # Create a child span
        with tracer.start_as_current_span("test.child_operation") as child:
            child.set_attribute("test.step", "child operation")
            child.add_event("Processing test request")
        
        span.add_event("Test span completed successfully")
        
        # Get trace info for response
        context = span.get_span_context()
        trace_id = format(context.trace_id, '032x')
        span_id = format(context.span_id, '016x')
    
    return {
        "status": "success",
        "message": "Test span created! Check Jaeger UI.",
        "trace_id": trace_id,
        "span_id": span_id,
        "jaeger_url": f"http://localhost:16686/trace/{trace_id}",
    }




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
