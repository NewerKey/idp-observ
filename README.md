# Observability Experimental Platfrom

This repository contains the experimental platform for the Bachelor's thesis, "Instrumenting Cross-System Development Workflows: A Study of Event Correlation and Distributed Tracing for GitLab-Jira Integration Using Modern Observability Platforms".
The platform is a fully-featured [Backstage.io](https://backstage.io/) instance that serves as the subject of the experiment.

The goal of this project is to build and validate a cross-system instrumentation layer that captures and correlates events from a developer's workflow across Jira, GitHub, and a CI/CD pipeline. The correlated data is visualized using the open-source observability platform, [Honeycomb](https://www.honeycomb.io/)

## 1. System Architecture

The complete system consists of three main parts:

- The Backstage Platform: The application being developed and observed. This is the core packages/app and packages/backend.

- The Observability Platform: A Jaegar platfrom, which receives and visualizes all OpenTelemetry data.

## Setup Local Development Environment

### Docker (Production Simulation)

2.  Build backstage app & Database
    `docker compose up --build`
