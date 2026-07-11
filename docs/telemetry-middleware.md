# Telemetry Middleware

The Telemetry Middleware is a Python FastAPI application that serves as the bridge between raw webhooks (Jira/GitLab) and the observability stack (OTel, Jaeger and Grafana).

## Project Structure

```tree
.
├── Dockerfile                  # Container definition
├── app
│   ├── main.py                 # Application Entry Point (Lifespan, Startup)
│   ├── telemetry.py            # OpenTelemetry SDK Configuration
│   ├── metrics.py              # Prometheus Metric Definitions
│   ├── id_generator.py         # Custom ContextVar for Deterministic IDs
│   ├── routers
│   │   ├── health.py           # Health Checks (Liveness/Readiness)
│   │   └── webhooks.py         # HTTP Ingestion & Validation
│   ├── schemas
│   │   ├── correlation_engine.py # Core: Deterministic ID Generation (HMAC-SHA256)
│   │   ├── mappers.py          # Logic: Cleaning & Mapping Raw JSON
│   │   ├── span_factory.py     # Factory: OTel Span Creation & Context Injection
│   │   └── unified_schema.py   # Data: UnifiedEvent Dataclass
│   └── services
│       ├── payload_service.py  # Local storage for raw webhook debugging
│       ├── state_manager.py    # In-memory state for multi-event metrics
│       └── webhooks_processor.py # Orchestrator: Connects Parsing -> Tracing -> Metrics
├── grafana/                    # Dashboards & Provisioning
├── prometheus.yml              # Prometheus Scraper Config
└── docker-compose.yml          # Local Stack Orchestration
```

## Execution Flow & Architecture

This outlines the architectural dependencies and the step-by-step lifecycle of a webhook event as it flows through the Telemetry Middleware.

### 1. High-Level Dependency Tree

This tree shows which files import and rely on others. The arrows (->) indicate "depends on".

The application is structured hierarchically, with the `main.py` entry point delegating to routers, which delegate to processors, and finally to the core schema logic.

- **`main.py`** (Entry Point)
  - `->` **`routers/webhooks.py`** (Ingestion Layer)
- **`routers/webhooks.py`**
  - `->` **`services/webhooks_processor.py`** (Orchestration Layer)
- **`services/webhooks_processor.py`**
  - `->` **`schemas/span_factory.py`** (Tracing Adapter)
  - `->` **`services/state_manager.py`** (Metrics "Judge")
- **`schemas/span_factory.py`**
  - `->` **`schemas/mappers.py`** (Data Normalization)
- **`schemas/mappers.py`**
  - `->` **`schemas/correlation_engine.py`** (Deterministic Hashing)

---

### 2. Execution Lifecycle (The Journey of a Webhook)

#### Phase 1: Ingestion (HTTP Layer)

- **Entry**: The FastAPI app (`main.py`) receives a `POST` request (e.g., `/webhooks/gitlab`).

- **Routing**: `routers/webhooks.py` validates the JSON payload.

- **Response**: Returns `200 OK` immediately (non-blocking) to prevent upstream timeouts and deactivation webhook setup from especially GitLab.

- **Queue**: The payload is passed to a `BackgroundTasks` worker.

#### Phase 2: Processing & ID Generation

- **Orchestration**: `services/webhooks_processor.py` picks up the task.

- **Mapping**: `schemas/mappers.py` parses the payload to extract the **Jira Key** (e.g., `TE-123`).

- **Correlation**: `schemas/correlation_engine.py` hashes the Jira Key (keyed HMAC-SHA256, via `TRACE_ID_HMAC_SECRET`) to generate the **Deterministic Trace ID**.

- **Tracing**: `schemas/span_factory.py` injects this ID into the OpenTelemetry Context and starts the Span.

#### Phase 3: DORA Metrics Calculation

This phase enforces the thesis hypothesis via `services/state_manager.py`.

- **Scenario A (Commit Event)**:
  - The processor calls `record_first_commit()`.
  - The **State Manager** locks memory and saves the timestamp, keyed by the **Trace ID**.
- **Scenario B (Deployment Event)**:
  - The processor calls `get_and_clear_commit_time()`.
  - **The Logic Check**:
    - **Control Group (Random IDs)**: The Deployment Trace ID does _not_ match the Commit Trace ID. Returns `None`. **Result**: Lead Time = `NaN`.
    - **Experimental Group (Deterministic IDs)**: The Trace IDs match. Returns `Timestamp`. **Result**: Lead Time = `(DeployTime - CommitTime)`.

#### Phase 4: Export

- **Metrics**: If Phase 3 was successful, the `LEAD_TIME_HISTOGRAM` is updated in Prometheus.

- **Tracing**: The Span is ended and exported to Jaeger via OTLP.

---

### 3. Visual Sequence Diagram

![alt text](image.png)
