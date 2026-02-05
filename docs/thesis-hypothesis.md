# Hypothesis

**Core Hypothesis:**

> Standard OpenTelemetry(OTel)'s random Trace ID generation creates fragmenred traces that prevent automated calculation of cross-event DORA metrics in distributed systems.

> A deterministic, content-based trace correlation approach using MD5-hashed Trace IDs from business identifiers (e.g., Jira issue keys) enables unified traces across asynchronous webhook events, making automated DORA metrics calculation possible.
