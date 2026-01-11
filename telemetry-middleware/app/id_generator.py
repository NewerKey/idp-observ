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
        ids = current_ids.get()
        if ids:
            return ids[0]
        return random.getrandbits(128)