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
from app.id_generator import DeterministicIdGenerator

# Import your custom generator, fallback to standard if missing
try:
    from .id_generator import DeterministicIdGenerator
    logger = logging.getLogger(__name__)
    logger.info("✅ Loaded DeterministicIdGenerator")
except ImportError:
    logger = logging.getLogger(__name__)
    logger.warning("⚠️ DeterministicIdGenerator not found, using RandomIdGenerator")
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
    """
    
    # 1. Create Resource (Metadata tags for Jaeger)
    resource = Resource.create({
        SERVICE_NAME: service_name,
        SERVICE_VERSION: service_version,
        "deployment.environment": "development",
        "telemetry.sdk.language": "python",
        "thesis.component": "middleware" # Useful tag for filtering
    })
    
    logger.info(f"📊 Creating OpenTelemetry resource: {service_name}")
    
    # 2. Create TracerProvider
    # If DeterministicIdGenerator is loaded, it overrides default random logic
    provider = TracerProvider(
        resource=resource,
        id_generator=DeterministicIdGenerator()
    )
    
    # 3. Configure OTLP Exporter (Jaeger)
    otlp_exporter = OTLPSpanExporter(
        endpoint=otlp_endpoint,
        insecure=True,
    )
    
    # 4. Add Processor (Batching improves performance)
    span_processor = BatchSpanProcessor(otlp_exporter)
    provider.add_span_processor(span_processor)
    
    # 5. Set Global Provider
    trace.set_tracer_provider(provider)
    
    logger.info("✅ OpenTelemetry initialized successfully")
    return trace.get_tracer(service_name, service_version)

def reset_telemetry():
    "Forces the global tracer provider to reset for testing."
    import importlib
    importlib.reload(trace)
    logger.info("🔄 OpenTelemetry global tracer provider reset")

def shutdown_telemetry():
    """Gracefully shutdown the tracer provider."""
    provider = trace.get_tracer_provider()
    if hasattr(provider, 'shutdown'):
        provider.shutdown()
        logger.info("🛑 OpenTelemetry shutdown complete")