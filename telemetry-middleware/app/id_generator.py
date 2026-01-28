"""
Deterministic ID Generator
Allows overriding TraceID and SpanID for specific requests via ContextVars.
"""
import random
import threading
from contextvars import ContextVar
from typing import Optional, Tuple
from opentelemetry.sdk.trace.id_generator import IdGenerator

# Thread-safe context variable to store IDs for the current request
# Stores a tuple: (trace_id: int, span_id: int)
current_ids: ContextVar[Optional[Tuple[int, int]]] = ContextVar("current_ids", default=None)

class DeterministicIdGenerator(IdGenerator):
    """
    Custom ID Generator that can output deterministic IDs when requested,
    or random IDs (standard behavior) otherwise.
    """
    
    def generate_span_id(self) -> int:
        """Get the specific Span ID if set, otherwise random."""
        ids = current_ids.get()
        if ids:
            return ids[1]
        return random.getrandbits(64)

    def generate_trace_id(self) -> int:
        """Get the specific Trace ID if set, otherwise random."""
        import os
        strategy = os.getenv("CORRELATION_STRATEGY", "standard").lower()
        ids = current_ids.get()
        if ids and strategy == "deterministic":
            return ids[0]
        return random.getrandbits(128)
    
class DeterministicContext:
    """
    Context Manager to safely set and unset deterministic IDs.
    
    Usage:
        with DeterministicContext(trace_id, span_id):
            tracer.start_as_current_span(...)
    """
    def __init__(self, trace_id: int, span_id: int):
        self.trace_id = trace_id
        self.span_id = span_id
        self.token: Optional[Token] = None

    def __enter__(self):
        # Set the IDs in the ContextVar and save the token
        self.token = current_ids.set((self.trace_id, self.span_id))
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        # Reset the ContextVar to its previous value (usually None)
        if self.token:
            current_ids.reset(self.token)