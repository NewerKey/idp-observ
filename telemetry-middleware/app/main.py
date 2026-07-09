"""
Telemetry Middleware - Main Application Entry Point

This FastAPI application receives webhook events from Jira and GitLab,
applies deterministic correlation (TraceID = HMAC-SHA256(secret, JiraKey)), and
exports unified observability signals to Jaeger and Prometheus.
"""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from opentelemetry import trace
from prometheus_fastapi_instrumentator import Instrumentator

from app.telemetry import setup_telemetry, shutdown_telemetry
from app.routers import health, webhooks


# Configure Logging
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
    Handles OpenTelemetry startup/shutdown to ensure no spans are lost.
    """
    # === STARTUP ===
    logger.info("Starting Telemetry Middleware...")
    
    # Initialize OpenTelemetry
    tracer = setup_telemetry(
        service_name=SERVICE_NAME,
        service_version=SERVICE_VERSION,
        otlp_endpoint=OTLP_ENDPOINT,
    )
    
    # Store tracer in app state for access in routes
    app.state.tracer = tracer
    
    # Create Startup Span (Verifies connectivity immediately)
    with tracer.start_as_current_span("startup.test") as span:
        span.set_attribute("test.message", "Telemetry Middleware started successfully")
        span.set_attribute("service.name", SERVICE_NAME)
        logger.info("Created startup test span")
    
    logger.info(f"Telemetry Middleware ready | Service: {SERVICE_NAME}")
    
    yield  # Application runs here
    
    # === SHUTDOWN ===
    logger.info("Shutting down Telemetry Middleware...")
    shutdown_telemetry()
    logger.info("Goodbye!")


tags_metadata = [
    {
        "name": "Health",
        "description": "Health check endpoints to monitor service status."
    },
    {
        "name": "Webhooks",
        "description": "Endpoints to receive webhook events from Jira and GitLab." 
    }
]

# FastAPI application
app = FastAPI(
    title="Telemetry Middleware",
    description="Deterministic Trace Correlation Engine for Jira and GitLab unified observability",
    version=SERVICE_VERSION,
    openapi_tags=tags_metadata,
    lifespan=lifespan
)

# === INSTRUMENTATION ===
# 1. Prometheus Metrics (DORA support)
# Exposes /metrics endpoint for Prometheus scraping
Instrumentator().instrument(app).expose(app)
logger.info("Prometheus /metrics endpoint exposed")

# 2. Routers
app.include_router(health.router, tags=["Health"])
app.include_router(webhooks.router, prefix="/webhooks")


@app.get("/")
async def root():
    """Root endpoint with service information."""
    return {
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "status": "running",
        "docs_url": "/docs",
        "health": "/health",
        "jaeger_url": "http://localhost:16686", # Helper link for demo
    }


@app.get("/test-span")
async def create_test_span():
    """
    Manual trigger to verify Jaeger integration.
    Generates a generic span without correlation logic.
    """
    tracer = trace.get_tracer(SERVICE_NAME)
    
    with tracer.start_as_current_span("test.manual_span") as span:
        span.set_attribute("test.purpose", "Verify Jaeger integration")
        span.add_event("Processing test request")
        
        # Get trace info for response
        ctx = span.get_span_context()
        trace_id = format(ctx.trace_id, '032x')
    
    return {
        "status": "success",
        "trace_id": trace_id,
        "jaeger_link": f"http://localhost:16686/trace/{trace_id}",
    }