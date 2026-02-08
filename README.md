# IDP - Observability: Unified Signal Architecure

![Status](https://img.shields.io/badge/status-active-success) ![Python](https://img.shields.io/badge/Python-3.11%2B-blue) ![Docker](https://img.shields.io/badge/Docker-Compose-orange) ![Thesis](https://img.shields.io/badge/Type-Thesis%20Project-purple)

By: Yvette Nartey

This project implements a Unified Signal Architecture for modern DevOps toolchains. It solves the "severed trace" problem by using **Deterministic Trace Correlation** to link asynchronous events from Jira and GitLab into a single, cohesive OpenTelemetry trace without requiring headers.

## System Architecture

The environment runs as a "Local Production" stack using Docker Compose.

![alt text](image.png)

## Key Components

| Component | Function |
| :-: | :-: |
| Telemetry Middleware | FastAPI service that correlates events and generates OTel signals. |
| Jaeger | Distributed tracing backend for visualizing happy path developer workflow |
| Prometheus | Time=series database for storing Lead Time and Deployment Frequency |
| Grafana | Visualizes metrics from Prometheus |
| Backstage | The IDP that shows signals into a developer-centric view |

## Project Structure

```tree
.
├── backstage-ote/                 # Internal Developer Portal (Backstage Monorepo)
│   ├── packages/
│   │   ├── app/                   # React Frontend (The UI)
│   │   └── backend/               # Node.js Backend (Catalog & Plugins)
│   ├── app-config.yaml            # Main Backstage Configuration
│   └── Dockerfile                 # IDP Container definition
├── docs/                          # Project Documentation
│   └── thesis_evidence/           # Screenshots & Raw Data
├── telemetry-middleware/          # Python Service (Trace Correlation Core)
│   ├── app/
│   │   ├── main.py                # Entry Point
│   │   ├── id_generator.py        # Deterministic ID Logic
│   │   ├── routers/               # API Endpoints (Webhooks)
│   │   ├── schemas/               # Data Models (Mappers & Factory)
│   │   └── services/              # Business Logic (State & Processor)
│   └── Dockerfile
├── .gitlab-ci.yml                 # CI/CD Pipeline Definitions
├── docker-compose.full.yaml       # Orchestrates the Full Stack (IDP + Middleware)
├── README.md
└── switch_experiment.sh           # Utility script for thesis experiments
```

## Key Features

- Deterministic Trace Correlation: Uses MD5-hashed Jira Keys to ensure trace continuity.
- Automated Lead Time for Changes and Deployment Frequency Calculation in real-time.
- Instrumented OTel for Traces, Metrics and Structured Logging.
- Built-in integration for Backstage with embedded Grafana dashbaord and links Jaeger view.

## Quick Start

### Prerequisites

- Docker Desktop
- Ngrok to expose local middleware to Jira & GitLab Cloud. You can use other cloud options like Gitpod to get secure links

### Clone the repository

```bash
git clone git@gitlab.com:experimental4520136/idp-observ.git
cd idp-observ
```

### Configure Environment

```bash
cp .env.example .env
```

### Start the Stack

This launches the middleware, jaeger, grafana, ngrok, prometheus and Backstage

`docker compose -f docker-compose.full.yaml up -d`

### Verify Installation

- [Middleware](http://localhost:8000/docs#/)
- [Jaeger UI](http://localhost:16686/)
- [Backtage IDP](http://localhost:7007/)
- [Grafana](http://localhost:3100/)
- [Prometheus](http://localhost:9090/targets)

## Testing

The [test suite](./telemetry-middleware/tests/) runs directly inside the Docker container to test and validate the middleware implementation for environmental consistency.

- Run all Tests

Execute the full pytest suite inside the running middleware container:

`docker exec -it telemetry-middleware pytest`

- Run Specific Tests

For example, to run only the thesis hypothesis tests (Control vs. Experimental groups):

`docker exec -it telemetry-middleware pytest tests/test_strategies.py -v`

- View Coverage

To generate a coverage report inside the container:

`docker exec -it telemetry-middleware pytest --cov=app tests/`

## Documentation

- [Telemetry Middleware](./docs/telemetry-middleware.md): Deep Dive into the application structure, correlation logic and event mapping.
- [Thesis Hypothesis](./docs/thesis-hypothesis.md): Explanation of the deterministic correlation theory
- [Thesis Experiments Runs Documentation and Results](./docs/thesis-results/)
- [Thesis Experiments Runs Artifacts](https://drive.google.com/drive/folders/1eSwBI1Y9HlasXUV1h93EaZhDKIJo400e?usp=sharing)

## References & Resources

### Core Concepts (Thesis Foundation)

- **Deterministic Tracing**: [OpenTelemetry Trace Specifications](https://opentelemetry.io/docs/specs/otel/trace/) - Understanding standard ID generation vs. the custom correlation implemented in this middleware.
- [OTel Extensibility](https://opentelemetry.io/docs/what-is-opentelemetry/#extensibility)
- **DORA Metrics**: [Google Cloud DevOps Research & Assessment (DORA)](https://dora.dev/) - The standard for measuring software delivery performance (Lead Time, Deployment Frequency).

### Tools & Frameworks

- **OpenTelemetry Python**: [OTel Python SDK Documentation](https://opentelemetry.io/docs/languages/python/) - The library used for generating spans and context propagation.
- **Backstage**: [Backstage.io Documentation](https://backstage.io/docs/overview/what-is-backstage) - The framework powering the Internal Developer Portal (IDP).
- **FastAPI**: [FastAPI Documentation](https://fastapi.tiangolo.com/) - The web framework used for the middleware's webhook ingestion.
- **Jaeger**: [Jaeger Tracing](https://www.jaegertracing.io/) - The distributed tracing backend used for visualization.
- **Prometheus**: [Prometheus.io](https://prometheus.io/) - The monitoring system and time series database used for metrics.

### Project Utilities

- **Ngrok**: [Ngrok Documentation](https://ngrok.com/docs) - Used for exposing the local middleware to public cloud webhooks.
- **Docker Compose**: [Compose Specification](https://docs.docker.com/compose/) - Used for orchestrating the multi-container local stack.
