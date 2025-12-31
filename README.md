# Observability Experimental Platfrom (idp-observe)

By Yvette Nartey

An experimental observability system. I created this system as a proof of concept idea for my Bachelor Thesis:

> Unified Workflow Observability in Platform Engineering: Automating DORA Metrics via Deterministic Trace Correlation and Unified Signals

---

## 📋 Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [Usage](#usage)
- [DORA Metrics](#dora-metrics)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Testing](#testing)
- [Contributing](#contributing)
- [License](#license)

---

## System Architecture

![Architecture](<System Context Diagram.jpg>)

The complete system consists of three main parts:

- The Backstage Platform: The application being developed and observed. This is the core packages/app and packages/backend.

- The Observability Platform: A Jaegar platfrom, which receives and visualizes all OpenTelemetry data.

## Setup Local Development Environment

### Docker (Production Simulation)

2.  Build backstage app & Database
    `docker compose up --build`
