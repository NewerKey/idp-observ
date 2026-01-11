"""
OpenTelemetry Configuration

Sets up the tracer provider, resource attributes, and Jaeger exporter
for the Telemetry Middleware.
"""

import logging
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.resources import Resource, SERVICE_NAME, SERVICE_VERSION
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from .id_generator import DeterministicIdGenerator

logger = logging.getLogger(__name__)

# Default configuration
DEFAULT_SERVICE_NAME = "telemetry-middleware"
DEFAULT_SERVICE_VERSION = "0.1.0"
DEFAULT_OTLP_ENDPOINT = "http://localhost:4317"


def setup_telemetry(
    service_name: str = DEFAULT_SERVICE_NAME,
    service_version: str = DEFAULT_SERVICE_VERSION,
    otlp_endpoint: str = DEFAULT_OTLP_ENDPOINT,
) -> trace.Tracer:
    """
    Initialize OpenTelemetry with Jaeger exporter.
    
    This function:
    1. Creates a Resource with service metadata
    2. Sets up a TracerProvider
    3. Configures the OTLP exporter for Jaeger
    4. Returns a tracer for creating spans
    
    Args:
        service_name: Name shown in Jaeger UI (default: telemetry-middleware)
        service_version: Version of this service
        otlp_endpoint: Jaeger OTLP endpoint (default: localhost:4317)
        
    Returns:
        A configured Tracer instance
    """
    
    # Step 1: Create Resource with service attributes
    # These appear as tags on every span in Jaeger
    resource = Resource.create({
        SERVICE_NAME: service_name,
        SERVICE_VERSION: service_version,
        "deployment.environment": "development",
        "telemetry.sdk.language": "python",
    })

    
    logger.info(f"📊 Creating OpenTelemetry resource: {service_name} v{service_version}")
    
    # Step 2: Create TracerProvider with the resource
    provider = TracerProvider(resource=resource,
                              id_generator=DeterministicIdGenerator())
    
    # Step 3: Configure OTLP exporter for Jaeger
    # Jaeger accepts OTLP on port 4317 (gRPC) or 4318 (HTTP)
    otlp_exporter = OTLPSpanExporter(
        endpoint=otlp_endpoint,
        insecure=True,  # Use insecure connection for local development
    )
    
    logger.info(f"📡 Configuring OTLP exporter: {otlp_endpoint}")
    
    # Step 4: Add BatchSpanProcessor for efficient export
    # Batches spans before sending to reduce network overhead
    span_processor = BatchSpanProcessor(otlp_exporter)
    provider.add_span_processor(span_processor)
    
    # Step 5: Set as global tracer provider
    trace.set_tracer_provider(provider)
    
    logger.info("✅ OpenTelemetry initialized successfully")
    
    # Return a tracer for this service
    return trace.get_tracer(service_name, service_version)


def get_tracer() -> trace.Tracer:
    """
    Get the current tracer instance.
    
    Use this after setup_telemetry() has been called.
    """
    return trace.get_tracer(DEFAULT_SERVICE_NAME)


def shutdown_telemetry():
    """
    Gracefully shutdown the tracer provider.
    
    Call this when the application is stopping to ensure
    all pending spans are exported.
    """
    provider = trace.get_tracer_provider()
    if hasattr(provider, 'shutdown'):
        provider.shutdown()
        logger.info("🛑 OpenTelemetry shutdown complete")
