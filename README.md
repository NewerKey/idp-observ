# 🚀 IDP-Observability: Deterministic Trace Correlation Middleware

By: Yvette Nuerkie Nartey

This project implements a Unified Signal Architecture for modern DevOps toolchains. It solves the "severed trace" problem by using Deterministic Trace Correlation to link asynchronous events from Jira and GitLab into a single, cohesive OpenTelemetry trace.

## 🛠 Key Features

- Deterministic Tracing: Uses MD5-hashed Jira keys to ensure cross-system trace continuity without header propagation.

- DORA Metrics Automation: Automatically calculates Lead Time for Changes (LTC) and Deployment Frequency.

- Observability Trifecta: Integrated Tracing, Metrics SDK.

- IDP Integration: Built-in support for Backstage with embedded Grafana and Jaeger views.
