# Thesis Experiment Execution Plan

**Total Runs:** 10

- **Control Group (Runs C1–C3):** Uses `standard` correlation. Represents the status quo (fragmented observability).

- **Experimental Group (Runs E1–E3):** Uses `deterministic` correlation. Represents the thesis contribution (unified observability).

---

## Phase 1: Control Group Execution

### Control Configuration

- **Strategy:** Standard (Random Trace IDs)
- **Environment Variable:** `CORRELATION_STRATEGY=standard`
- **Goal:** Demonstrate that without deterministic correlation, traces are disconnected and DORA metrics cannot be calculated.

### Control Run Schedule

| Run ID | Jira Key | Branch Name       | Expected Result   |
| ------ | -------- | ----------------- | ----------------- |
| C1     | TE-72    | `TE-72-telemetry` | Fragmented Traces |
| C2     | TE-73    | `TE-73-telemetry` | Fragmented Traces |
| C3     | TE-74    | `TE-74-telemetry` | Fragmented Traces |
| C4     | TE-75    | `TE-75-telemetry` | Fragmented Traces |
| C5     | TE-76    | `TE-76-telemetry` | Fragmented Traces |

### Control Setup Instructions

- 1. Stop the current stack:

```bash
docker compose -f docker-compose.full.yaml down
```

- Update `.env` file: Set `CORRELATION_STRATEGY=standard`

- Start the stack:

```bash
docker-compose -f docker-compose.full.yaml up -d
```

- Execute Script:

```bash
python3 run_thesis_experiment.py control
```

---

## Phase 2: Experimental Group Execution

### Experimental Configuration

- **Strategy:** Deterministic (Hash-based Trace IDs)
- **Environment Variable:** `CORRELATION_STRATEGY=deterministic`
- **Goal:** Demonstrate that deterministic correlation unifies traces and enables accurate Lead Time calculation.

### Experimental Run Schedule

| Run ID | Jira Key | Branch Name       | Expected Result                    |
| ------ | -------- | ----------------- | ---------------------------------- |
| E1     | TE-80    | `TE-80-telemetry` | Unified Trace (1 continuous trace) |
| E2     | TE-81    | `TE-81-telemetry` | Unified Trace (1 continuous trace) |
| E3     | TE-82    | `TE-82-telemetry` | Unified Trace (1 continuous trace) |
| E4     | TE-83    | `TE-83-telemetry` | Unified Trace (1 continuous trace) |
| E5     | TE-84    | `TE-84-telemetry` | Unified Trace (1 continuous trace) |

### Experimental Setup Instructions

- **Critical:** Stop the current stack to clear memory state:

```bash
docker compose -f docker-compose.full.yaml  down
```

- Update `.env` file: Set `CORRELATION_STRATEGY=deterministic`

- Start the stack:

```bash
docker-compose -f docker-compose.full.yaml up -d
```

- Execute Script:

```bash
python3 run_thesis_experiment.py experimental
```

---

## Detailed Execution Steps (Per Run)

The following 5-step workflow is performed automatically by the script for every run (C1–C3 and E1–E3).

### Step 1: Issue Creation (Jira)

- **Action:** A `jira:issue_created` webhook is sent to the middleware.
- **Data:** Timestamp T+0 minutes, Status "To Do", Jira Key (e.g., TE-72).
- **System Behavior:** The middleware starts a root span. In Experimental mode, the Trace ID is generated from `MD5("TE-72")`.

### Step 2: Source Code Integration (GitLab)

- **Action:** A `push` webhook is sent to the middleware.
- **Data:** Timestamp T+5 minutes, Ref `refs/heads/TE-72-telemetry`.
- **System Behavior:** The middleware extracts "TE-72" from the branch name. In Experimental mode, it generates the matching Trace ID, linking this event to Step 1.

### Step 3: CI/CD Pipeline (GitLab)

- **Action:** Three pipeline webhooks are sent (Pending -> Running -> Success).
- **Data:** Timestamp T+10 minutes.
- **System Behavior:** The middleware records these as child spans representing the build duration.

### Step 4: Deployment (GitLab)

- **Action:** A `deployment` webhook is sent indicating success in production.
- **Data:** Timestamp T+15 minutes.
- **System Behavior:**
  - **Control:** The system fails to find the start time. Metric = NaN.
  - **Experimental:** The system locates the commit timestamp from Step 2 using the Trace ID.
  - **Calculation:** Lead Time = Deployment Time (T+15) - Commit Time (T+5) = 10 Minutes (600 seconds).

### Step 5: Delivery Completion (Jira)

- **Action:** A `jira:issue_updated` webhook is sent.
- **Data:** Timestamp T+20 minutes, Status Transition "To Do" -> "Done".
- **System Behavior:** The middleware closes the root span, completing the full end-to-end trace.

---

## Data Collection Requirements

After each run is completed by the script, collect the following evidence before proceeding.

### 1. Jaeger Screenshot\*\*

- **Query:** Search for traces matching the Jira Key (e.g., "TE-72").
- **Verify:**
  - Control: 3 distinct traces should appear.
  - Experimental: 1 single trace should appear containing Jira, Push, and Deployment spans.

### 2. Prometheus/Grafana Screenshot\*\*

- **Query:** `lead_time_seconds`
- **Verify:**
  - Control: No data point or NaN.
  - Experimental: A value of exactly 600.0 seconds.

### 3. Text Report\*\*

- Copy the output block generated by the Python script (contains start/end times and metadata) and save it to results document.
