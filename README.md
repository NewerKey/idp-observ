# 🚀 IDP-Observability: Deterministic Trace Correlation Middleware

By: Yvette Nuerkie Nartey

This project implements a Unified Signal Architecture for modern DevOps toolchains. It solves the "severed trace" problem by using Deterministic Trace Correlation to link asynchronous events from Jira and GitLab into a single, cohesive OpenTelemetry trace.

## Key Features

- Deterministic Tracing: Uses MD5-hashed Jira keys to ensure cross-system trace continuity without header propagation.

- DORA Metrics Automation: Automatically calculates Lead Time for Changes (LTC) and Deployment Frequency.

- Observability Trifecta: Integrated Tracing, Metrics and Structured Logging

- IDP Integration: Built-in support for Backstage with embedded Grafana and link Jaeger views.

## System Architecture

The environment runs as a "Local Production" stack using Docker Compose.

- Jira/GitLab: Send asynchronous webhooks to the middleware via Ngrok.
- Telemetry Middleware: Correlates events and generates OTel signals.

- Observability Stack: Prometheus (Metrics) and Jaeger (Traces/Logs) store the data snd Grafana for visualizing Metrics.

- Developer Portal: Backstage aggregates these signals into a "Single Pane of Glass".

## Prerequisites

- Docker
- Python 3.10+ (for local development).
- Ngrok (required for receiving real webhooks from Jira/GitLab Cloud). You can use other cloud options like Gitpod to get secure links

## Quick Start

- Clone the repository

You can do so via HTTPs as well

```bash
git clone git@gitlab.com:experimental4520136/idp-observ.git
cd idp-observ
cp .env.example .env
```

- Set Environment Variables

- Start the application: This starts the full observability stack including backstage.

`docker-compose -f docker-compose.full.yaml up -d`

## Experimental Tech Stack

- [OpenTelemetry](https://opentelemetry.io/)
- Grafana
- Python(FasTAPI)
